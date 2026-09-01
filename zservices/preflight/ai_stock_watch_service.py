"""
文件路径：zservices/preflight/ai_stock_watch_service.py
文件名：ai_stock_watch_service.py
文件职责：基于项目点时行情、交易日历和 A 轨账户事实生成 research-only 关注股概率、价格线与触线状态。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from config.unified_config_v2 import get_backtest_config
from zinfra.utils.atomic_file_writer import AtomicFileWriter

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

STOCK_WATCH_SCHEMA_VERSION = "ai_stock_watch_report_v1"
STOCK_WATCH_METHOD_VERSION = "point_in_time_historical_analogs_v1"
STOCK_WATCH_HORIZONS = (1, 5, 10, 20)
MIN_ANALOG_SAMPLES = 30
STOCK_WATCH_STORE_SCHEMA_VERSION = "ai_stock_watchlist_store_v1"
STOCK_WATCH_MAINTENANCE_RECEIPT_SCHEMA_VERSION = "ai_stock_watch_maintenance_receipt_v1"
STOCK_WATCH_SOURCES = frozenset({"manual", "ai_discovery", "exited"})
DEFAULT_STOCK_WATCH_ROOT = Path("ai_trading/runtime/watchlist")
AI_STOCK_WATCH_TEST_ROOT = Path("ai_trading/test")
_SYMBOL_PATTERN = re.compile(r"^[0-9]{6}\.(?:SH|SZ|BJ)$")
_REPLAY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _text_digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _json_text(payload: Mapping[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _json_digest(payload: Mapping[str, object]) -> str:
    return _text_digest(_json_text(payload))


def _round_rate(value: float) -> float:
    return round(float(value), 8)


def _safe_number(value: object) -> float | None:
    if not isinstance(value, (str, int, float)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _require_number(value: object, *, field: str) -> float:
    result = _safe_number(value)
    if result is None:
        raise ValueError(f"ai_stock_watch_number_invalid:{field}")
    return result


def _require_index(value: object) -> int:
    if not isinstance(value, int):
        raise ValueError("ai_stock_watch_feature_index_invalid")
    return value


def _require_state(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("ai_stock_watch_feature_state_invalid")
    return dict(value)


def _display_path(path: Path, *, project: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(project).as_posix()
    except ValueError:
        return resolved.as_posix()


def resolve_ai_stock_watch_root(
    *,
    project_root: str | Path,
    watch_root: str | Path | None = None,
) -> Path:
    # 延迟导入以避免 exchange -> request -> stock_watch 的模块初始化循环。
    from zservices.preflight.ai_trading_decision_exchange_service import DEFAULT_REPLAY_RUNS_ROOT

    project = Path(project_root).resolve()
    raw_root = DEFAULT_STOCK_WATCH_ROOT if watch_root is None else Path(watch_root)
    resolved = (raw_root if raw_root.is_absolute() else project / raw_root).resolve()
    default_root = (project / DEFAULT_STOCK_WATCH_ROOT).resolve()
    test_root = (project / AI_STOCK_WATCH_TEST_ROOT).resolve()
    replay_runs_root = (project / DEFAULT_REPLAY_RUNS_ROOT).resolve()
    try:
        is_test_root = resolved.is_relative_to(test_root) and resolved.name == "watchlist"
    except (OSError, RuntimeError):
        is_test_root = False
    try:
        replay_relative = resolved.relative_to(replay_runs_root)
        is_replay_watch_root = (
            len(replay_relative.parts) == 2
            and _REPLAY_ID_PATTERN.fullmatch(replay_relative.parts[0]) is not None
            and replay_relative.parts[1] == "watchlist"
        )
    except ValueError:
        is_replay_watch_root = False
    if resolved != default_root and not is_test_root and not is_replay_watch_root:
        raise ValueError("ai_stock_watch_root_outside_allowed_roots")
    return resolved


def _load_open_calendar(path: Path) -> list[str]:
    frame = pd.read_csv(path, usecols=["cal_date", "is_open"], dtype={"cal_date": str})
    frame["cal_date"] = frame["cal_date"].astype(str).str.replace("-", "", regex=False).str.zfill(8)
    open_rows = frame[pd.to_numeric(frame["is_open"], errors="coerce") == 1]
    return sorted({f"{value[:4]}-{value[4:6]}-{value[6:8]}" for value in open_rows["cal_date"]})


def _load_account_holdings(path: Path, *, as_of_date: str) -> set[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("ai_stock_watch_account_payload_invalid")
    if str(payload.get("as_of_date") or "") != as_of_date:
        raise ValueError("ai_stock_watch_account_date_mismatch")
    positions = payload.get("positions")
    holdings: set[str] = set()
    if isinstance(positions, Mapping):
        for raw_symbol, raw_position in positions.items():
            shares = _safe_number(dict(raw_position).get("shares")) if isinstance(raw_position, Mapping) else None
            if shares is not None and shares > 0.0:
                holdings.add(str(raw_symbol).strip().upper())
    elif isinstance(positions, list):
        for raw_position in positions:
            if not isinstance(raw_position, Mapping):
                continue
            row = dict(raw_position)
            symbol = str(row.get("symbol") or "").strip().upper()
            shares = _safe_number(row.get("shares") or row.get("quantity"))
            if symbol and shares is not None and shares > 0.0:
                holdings.add(symbol)
    else:
        raise ValueError("ai_stock_watch_account_positions_invalid")
    return holdings


def _resolve_account_path(project: Path, *, as_of_date: str, account_path: str | Path | None) -> Path:
    if account_path is not None:
        path = Path(account_path)
        return path if path.is_absolute() else project / path
    root = project / "ai_trading" / "runtime" / "accounts" / "A"
    exact = root / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json"
    if exact.is_file():
        return exact
    latest = root / "account_snapshot_last.json"
    if latest.is_file():
        return latest
    raise ValueError("ai_stock_watch_account_snapshot_missing")


def _load_watchlist_store(path: Path) -> JsonDict:
    if not path.is_file():
        return {
            "schema_version": STOCK_WATCH_STORE_SCHEMA_VERSION,
            "research_only": True,
            "automatic_buy": False,
            "last_reconciled_as_of": None,
            "entries": [],
        }
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError("ai_stock_watch_store_invalid")
    store = dict(payload)
    if (
        store.get("schema_version") != STOCK_WATCH_STORE_SCHEMA_VERSION
        or store.get("research_only") is not True
        or store.get("automatic_buy") is not False
    ):
        raise ValueError("ai_stock_watch_store_contract_invalid")
    entries = store.get("entries")
    if not isinstance(entries, list):
        raise ValueError("ai_stock_watch_store_entries_invalid")
    seen: set[str] = set()
    for value in entries:
        if not isinstance(value, Mapping):
            raise ValueError("ai_stock_watch_store_entry_invalid")
        row = dict(value)
        symbol = str(row.get("symbol") or "").strip().upper()
        sources = row.get("sources")
        if (
            _SYMBOL_PATTERN.fullmatch(symbol) is None
            or symbol in seen
            or not isinstance(sources, list)
            or not sources
            or any(source not in STOCK_WATCH_SOURCES for source in sources)
        ):
            raise ValueError("ai_stock_watch_store_entry_invalid")
        first_added = str(row.get("first_added_as_of") or "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", first_added):
            raise ValueError("ai_stock_watch_store_entry_date_invalid")
        seen.add(symbol)
    return store


def _normalize_additions(additions: Sequence[Mapping[str, object]], *, as_of_date: str) -> JsonRows:
    normalized: JsonRows = []
    for value in additions:
        row = dict(value)
        symbol = str(row.get("symbol") or "").strip().upper()
        source = str(row.get("source") or "").strip()
        added_as_of = str(row.get("added_as_of") or as_of_date)
        if (
            _SYMBOL_PATTERN.fullmatch(symbol) is None
            or source not in STOCK_WATCH_SOURCES
            or added_as_of != as_of_date
        ):
            raise ValueError("ai_stock_watch_addition_invalid")
        normalized.append({"symbol": symbol, "source": source, "added_as_of": added_as_of})
    return normalized


def _reconcile_watchlist_store(
    store: Mapping[str, object],
    *,
    as_of_date: str,
    holdings: set[str],
    additions: Sequence[Mapping[str, object]],
) -> tuple[JsonDict, list[str]]:
    previous_date = str(store.get("last_reconciled_as_of") or "")
    if previous_date and previous_date > as_of_date:
        raise ValueError("ai_stock_watch_store_date_regression")
    raw_entries = store.get("entries")
    if not isinstance(raw_entries, list):
        raise ValueError("ai_stock_watch_store_entries_invalid")
    entries_by_symbol: dict[str, JsonDict] = {}
    removed_holdings: list[str] = []
    for value in raw_entries:
        if not isinstance(value, Mapping):
            raise ValueError("ai_stock_watch_store_entry_invalid")
        row = dict(value)
        symbol = str(row.get("symbol") or "").strip().upper()
        if symbol in holdings:
            removed_holdings.append(symbol)
            continue
        entries_by_symbol[symbol] = row
    for addition in _normalize_additions(additions, as_of_date=as_of_date):
        symbol = str(addition["symbol"])
        if symbol in holdings:
            if symbol not in removed_holdings:
                removed_holdings.append(symbol)
            continue
        source = str(addition["source"])
        existing = entries_by_symbol.get(symbol)
        if existing is None:
            entries_by_symbol[symbol] = {
                "symbol": symbol,
                "sources": [source],
                "first_added_as_of": as_of_date,
            }
            continue
        raw_sources = existing.get("sources")
        if not isinstance(raw_sources, list):
            raise ValueError("ai_stock_watch_store_entry_invalid")
        existing["sources"] = sorted({str(value) for value in raw_sources} | {source})
    entries = [entries_by_symbol[symbol] for symbol in sorted(entries_by_symbol)]
    return (
        {
            "schema_version": STOCK_WATCH_STORE_SCHEMA_VERSION,
            "research_only": True,
            "automatic_buy": False,
            "last_reconciled_as_of": as_of_date,
            "entries": entries,
        },
        sorted(removed_holdings),
    )


def _ensure_idempotent_output(path: Path, content: str) -> None:
    if not path.exists():
        return
    if not path.is_file() or path.read_text(encoding="utf-8") != content:
        raise ValueError(f"ai_stock_watch_maintenance_output_conflict:{path.name}")


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    AtomicFileWriter.write_text(path, _json_text(payload), encoding="utf-8", backup=False)


def _load_symbol_frame(path: Path, *, symbol: str, as_of_date: str, open_dates: set[str]) -> pd.DataFrame:
    required = ["trade_date", "symbol", "open", "high", "low", "close", "pct_chg", "volume", "amount"]
    frame = pd.read_csv(path, usecols=required)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    frame = frame[(frame["trade_date"].notna()) & (frame["trade_date"] <= as_of_date)].copy()
    if frame.empty or str(frame.iloc[-1]["trade_date"]) != as_of_date:
        raise ValueError(f"ai_stock_watch_exact_price_date_missing:{symbol}")
    if set(frame["symbol"].astype(str)) != {symbol}:
        raise ValueError(f"ai_stock_watch_symbol_identity_mismatch:{symbol}")
    if frame["trade_date"].duplicated().any():
        raise ValueError(f"ai_stock_watch_duplicate_trade_date:{symbol}")
    if any(str(value) not in open_dates for value in frame["trade_date"]):
        raise ValueError(f"ai_stock_watch_non_calendar_bar:{symbol}")
    for column in required[2:]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame[required[2:]].isna().any().any():
        raise ValueError(f"ai_stock_watch_price_value_invalid:{symbol}")
    if (frame[["open", "high", "low", "close"]] <= 0.0).any().any():
        raise ValueError(f"ai_stock_watch_nonpositive_price:{symbol}")
    return frame.sort_values("trade_date").reset_index(drop=True)


def _build_adjusted_path(frame: pd.DataFrame) -> pd.DataFrame:
    changes = pd.to_numeric(frame["pct_chg"], errors="coerce") / 100.0
    if changes.isna().any() or (changes <= -1.0).any():
        raise ValueError("ai_stock_watch_pct_change_invalid")
    relative_close = (1.0 + changes).cumprod()
    latest_close = float(frame.iloc[-1]["close"])
    scale = latest_close / float(relative_close.iloc[-1])
    adjusted_close = relative_close * scale
    raw_close = pd.to_numeric(frame["close"], errors="coerce")
    adjusted = frame[["trade_date", "volume", "amount"]].copy()
    adjusted["close"] = adjusted_close
    for column in ("open", "high", "low"):
        adjusted[column] = adjusted_close * pd.to_numeric(frame[column], errors="coerce") / raw_close
    if not np.isfinite(adjusted[["open", "high", "low", "close"]].to_numpy(dtype=float)).all():
        raise ValueError("ai_stock_watch_adjusted_path_invalid")
    return adjusted


def _feature_row(frame: pd.DataFrame, index: int) -> JsonDict | None:
    if index < 60:
        return None
    close = frame["close"].to_numpy(dtype=float)
    current = float(close[index])
    metrics: JsonDict = {}
    for horizon in (5, 10, 20, 60):
        previous = float(close[index - horizon])
        window = close[index - horizon + 1 : index + 1]
        if previous <= 0.0 or len(window) != horizon:
            return None
        metrics[f"return_{horizon}d"] = float(current / previous - 1.0)
        metrics[f"close_to_ma{horizon}_pct"] = float(current / float(np.mean(window)) - 1.0)
    window_60 = close[index - 59 : index + 1]
    rolling_high = float(np.max(window_60))
    pct = pd.Series(close[index - 20 : index + 1]).pct_change().dropna().to_numpy(dtype=float)
    if rolling_high <= 0.0 or len(pct) != 20:
        return None
    metrics["drawdown_from_60d_high"] = float(current / rolling_high - 1.0)
    metrics["volatility_20d"] = float(np.std(pct, ddof=0))
    amount = frame["amount"].to_numpy(dtype=float)
    amount_mean = float(np.mean(amount[index - 19 : index + 1]))
    metrics["amount_ratio_20d"] = float(amount[index] / amount_mean) if amount_mean > 0.0 else 0.0
    metrics["index"] = int(index)
    return metrics


def _trend_bucket(row: Mapping[str, object]) -> str:
    ma20 = _require_number(row.get("close_to_ma20_pct"), field="close_to_ma20_pct")
    ma60 = _require_number(row.get("close_to_ma60_pct"), field="close_to_ma60_pct")
    ret20 = _require_number(row.get("return_20d"), field="return_20d")
    if ma20 > 0.0 and ma60 > 0.0 and ret20 > 0.0:
        return "trend_up"
    if ma20 < 0.0 and ma60 < 0.0 and ret20 < 0.0:
        return "trend_down"
    return "mixed"


def _tertile(value: float, lower: float, upper: float) -> str:
    if value <= lower:
        return "low"
    if value >= upper:
        return "high"
    return "middle"


def _state_thresholds(rows: JsonRows) -> tuple[float, float, float, float]:
    drawdowns = np.asarray(
        [
            _require_number(row.get("drawdown_from_60d_high"), field="drawdown_from_60d_high")
            for row in rows
        ],
        dtype=np.float64,
    )
    volatilities = np.asarray(
        [_require_number(row.get("volatility_20d"), field="volatility_20d") for row in rows],
        dtype=np.float64,
    )
    dd_lower, dd_upper = np.quantile(drawdowns, [1.0 / 3.0, 2.0 / 3.0])
    vol_lower, vol_upper = np.quantile(volatilities, [1.0 / 3.0, 2.0 / 3.0])
    return float(dd_lower), float(dd_upper), float(vol_lower), float(vol_upper)


def _set_state(row: JsonDict, *, thresholds: tuple[float, float, float, float]) -> None:
    dd_lower, dd_upper, vol_lower, vol_upper = thresholds
    trend = _trend_bucket(row)
    location = _tertile(
        _require_number(row.get("drawdown_from_60d_high"), field="drawdown_from_60d_high"),
        dd_lower,
        dd_upper,
    )
    volatility = _tertile(
        _require_number(row.get("volatility_20d"), field="volatility_20d"),
        vol_lower,
        vol_upper,
    )
    row["state"] = {"trend": trend, "location": location, "volatility": volatility}


def _annotate_states(rows: JsonRows, current: JsonDict) -> tuple[JsonRows, JsonDict, JsonDict]:
    minimum_expanding_history = 30
    annotated: JsonRows = []
    for index, row in enumerate(rows):
        prior = rows[:index]
        if len(prior) < minimum_expanding_history:
            continue
        _set_state(row, thresholds=_state_thresholds(prior))
        annotated.append(row)
    current_thresholds = _state_thresholds(rows)
    dd_lower, dd_upper, vol_lower, vol_upper = current_thresholds
    thresholds: JsonDict = {
        "drawdown_tertiles": [_round_rate(float(dd_lower)), _round_rate(float(dd_upper))],
        "volatility_tertiles": [_round_rate(float(vol_lower)), _round_rate(float(vol_upper))],
        "historical_state_semantics": "expanding_prior_only_minimum_30_feature_rows",
    }
    _set_state(current, thresholds=current_thresholds)
    return annotated, current, thresholds


def _matching_rows(rows: JsonRows, current_state: Mapping[str, object], *, horizon: int, frame_size: int, min_samples: int) -> tuple[JsonRows, str, JsonDict]:
    matured = [row for row in rows if _require_index(row.get("index")) + 1 + horizon < frame_size]
    levels = (
        ("full_state", ("trend", "location", "volatility")),
        ("trend_location", ("trend", "location")),
        ("trend_only", ("trend",)),
        ("all_history", ()),
    )
    counts: JsonDict = {}
    selected: JsonRows = []
    selected_level = "all_history"
    for level, keys in levels:
        candidates = [
            row
            for row in matured
            if all(_require_state(row.get("state")).get(key) == current_state.get(key) for key in keys)
        ]
        counts[level] = len(candidates)
        selected = candidates
        selected_level = level
        if len(candidates) >= min_samples:
            break
    return selected, selected_level, counts


def _max_drawdown(highs: np.ndarray, lows: np.ndarray) -> float:
    running_high = np.maximum.accumulate(highs)
    drawdowns = np.maximum((running_high - lows) / running_high, 0.0)
    return float(np.max(drawdowns))


def _outcome(frame: pd.DataFrame, *, sample_index: int, horizon: int, round_trip_cost: float) -> JsonDict:
    entry_index = sample_index + 1
    exit_index = entry_index + horizon
    entry_open = float(frame.iloc[entry_index]["open"])
    exit_open = float(frame.iloc[exit_index]["open"])
    window = frame.iloc[entry_index : exit_index + 1]
    highs = window["high"].to_numpy(dtype=float)
    lows = window["low"].to_numpy(dtype=float)
    gross = float(exit_open / entry_open - 1.0)
    direction = "up" if gross > round_trip_cost else "down" if gross < -round_trip_cost else "flat"
    return {
        "direction": direction,
        "gross_return": gross,
        "fee_after_return": gross - round_trip_cost,
        "mfe": max(float(np.max(highs) / entry_open - 1.0), 0.0),
        "mae": max(float(entry_open - np.min(lows)) / entry_open, 0.0),
        "max_drawdown": _max_drawdown(highs, lows),
    }


def _wilson_interval(count: int, total: int) -> list[float]:
    if total <= 0:
        return []
    z = 1.959963984540054
    proportion = count / total
    denominator = 1.0 + z * z / total
    center = (proportion + z * z / (2.0 * total)) / denominator
    margin = z * math.sqrt((proportion * (1.0 - proportion) + z * z / (4.0 * total)) / total) / denominator
    return [round(max(0.0, center - margin) * 100.0, 1), round(min(1.0, center + margin) * 100.0, 1)]


def _distribution(values: Sequence[float]) -> JsonDict:
    array = np.asarray(list(values), dtype=float)
    return {
        "mean": _round_rate(float(np.mean(array))),
        "median": _round_rate(float(np.median(array))),
        "p10": _round_rate(float(np.quantile(array, 0.10))),
        "p90": _round_rate(float(np.quantile(array, 0.90))),
    }


def _probability_report(frame: pd.DataFrame, *, commission: float, slippage: float, min_samples: int) -> JsonDict:
    feature_rows = [row for index in range(60, len(frame)) if (row := _feature_row(frame, index)) is not None]
    if len(feature_rows) < 2:
        horizons = {
            f"H{horizon}": {
                "status": "insufficient_evidence",
                "sample_count": 0,
                "minimum_sample_count": min_samples,
                "reason": "insufficient_feature_history",
            }
            for horizon in STOCK_WATCH_HORIZONS
        }
        return {
            "status": "insufficient_evidence",
            "reason": "insufficient_feature_history",
            "horizons": horizons,
        }
    current = feature_rows[-1]
    historical = feature_rows[:-1]
    historical, current, thresholds = _annotate_states(historical, current)
    current_state = _require_state(current.get("state"))
    round_trip_cost = 2.0 * (commission + slippage)
    by_horizon: JsonDict = {}
    for horizon in STOCK_WATCH_HORIZONS:
        selected, level, level_counts = _matching_rows(
            historical,
            current_state,
            horizon=horizon,
            frame_size=len(frame),
            min_samples=min_samples,
        )
        sample_count = len(selected)
        if sample_count < min_samples:
            by_horizon[f"H{horizon}"] = {
                "status": "insufficient_evidence",
                "sample_count": sample_count,
                "minimum_sample_count": min_samples,
                "fallback_level": level,
                "candidate_counts_by_level": level_counts,
            }
            continue
        outcomes = [
            _outcome(
                frame,
                sample_index=_require_index(row.get("index")),
                horizon=horizon,
                round_trip_cost=round_trip_cost,
            )
            for row in selected
        ]
        direction_rows: JsonDict = {}
        for direction in ("up", "flat", "down"):
            count = sum(1 for row in outcomes if row["direction"] == direction)
            direction_rows[direction] = {
                "count": count,
                "probability_pct": round(count * 100.0 / sample_count, 1),
                "wilson_95_pct": _wilson_interval(count, sample_count),
            }
        by_horizon[f"H{horizon}"] = {
            "status": "ready",
            "sample_count": sample_count,
            "minimum_sample_count": min_samples,
            "fallback_level": level,
            "fallback_used": level != "full_state",
            "candidate_counts_by_level": level_counts,
            "direction": direction_rows,
            "fee_after_return": _distribution(
                [_require_number(row.get("fee_after_return"), field="fee_after_return") for row in outcomes]
            ),
            "mfe": _distribution([_require_number(row.get("mfe"), field="mfe") for row in outcomes]),
            "mae": _distribution([_require_number(row.get("mae"), field="mae") for row in outcomes]),
            "max_drawdown": _distribution(
                [_require_number(row.get("max_drawdown"), field="max_drawdown") for row in outcomes]
            ),
        }
    ready_count = sum(1 for row in by_horizon.values() if isinstance(row, Mapping) and row.get("status") == "ready")
    visible_features = {
        key: _round_rate(_require_number(value, field=key))
        for key, value in current.items()
        if key not in {"index", "state"}
    }
    return {
        "status": "ready" if ready_count == len(STOCK_WATCH_HORIZONS) else "partial",
        "method_version": STOCK_WATCH_METHOD_VERSION,
        "point_in_time": True,
        "alpha_evidence": False,
        "entry_semantics": "observe_at_close_enter_next_open_exit_open_after_horizon",
        "direction_semantics": "up_if_gross_above_round_trip_cost_down_if_below_negative_cost_else_flat",
        "commission": commission,
        "slippage": slippage,
        "round_trip_cost_rate": round_trip_cost,
        "probability_precision": "rounded_to_0.1_percentage_point_with_wilson_95_interval",
        "current_features": visible_features,
        "current_state": current_state,
        "state_thresholds": thresholds,
        "horizons": by_horizon,
    }


def _price_zones(frame: pd.DataFrame, *, event_state: Mapping[str, object]) -> JsonDict:
    if len(frame) < 61:
        return {"status": "insufficient_evidence", "automatic_buy": False, "reason": "requires_61_bars"}
    close = frame["close"].to_numpy(dtype=float)
    high = frame["high"].to_numpy(dtype=float)
    low = frame["low"].to_numpy(dtype=float)
    current_close = float(close[-1])
    ma20 = float(np.mean(close[-20:]))
    ma60 = float(np.mean(close[-60:]))
    low20 = float(np.min(low[-20:]))
    previous_close = close[-21:-1]
    true_ranges = np.maximum.reduce(
        [
            high[-20:] - low[-20:],
            np.abs(high[-20:] - previous_close),
            np.abs(low[-20:] - previous_close),
        ]
    )
    atr20 = float(np.mean(true_ranges))
    support_candidates = [value for value in (ma20, ma60, low20) if value <= current_close]
    support = max(support_candidates) if support_candidates else low20
    observation = [support - 0.50 * atr20, support + 0.50 * atr20]
    trial = [support - 0.25 * atr20, support + 0.25 * atr20]
    confirmation = float(np.max(high[-11:-1]))
    cancellation = max(support - atr20, low20 - 0.25 * atr20)
    today_low = float(low[-1])
    today_high = float(high[-1])
    invalidated = bool(event_state.get("invalidated", False))
    touched_observation = today_low <= observation[1] and today_high >= observation[0]
    touched_trial = today_low <= trial[1] and today_high >= trial[0]
    confirmed = current_close >= confirmation and float(close[-2]) < confirmation
    cancelled = current_close < cancellation
    if invalidated:
        state = "cancelled_by_event"
    elif cancelled:
        state = "cancelled_by_price"
    elif confirmed:
        state = "right_side_confirmed"
    elif touched_trial:
        state = "trial_zone_touched"
    elif touched_observation:
        state = "observation_zone_touched"
    else:
        state = "waiting"
    return {
        "status": "ready",
        "zones_valid": not invalidated and not cancelled,
        "automatic_buy": False,
        "current_state": state,
        "current_close": round(current_close, 2),
        "atr20": round(atr20, 4),
        "support_anchor": round(support, 2),
        "observation_zone": [round(observation[0], 2), round(observation[1], 2)],
        "trial_zone": [round(trial[0], 2), round(trial[1], 2)],
        "confirmation_line": round(confirmation, 2),
        "cancellation_line": round(cancellation, 2),
        "touch": {
            "observation_zone_touched": touched_observation,
            "trial_zone_touched": touched_trial,
            "confirmation_line_crossed": confirmed,
            "cancellation_line_breached": cancelled,
        },
        "event_state": dict(event_state),
    }


def _normalize_event_state(value: object) -> JsonDict:
    row = dict(value) if isinstance(value, Mapping) else {}
    invalidated = bool(row.get("invalidated", False))
    reason = str(row.get("reason") or "").strip()
    evidence_time = str(row.get("evidence_time") or "").strip()
    source_url = str(row.get("source_url") or "").strip()
    if invalidated and (not reason or not evidence_time or not source_url.startswith("https://")):
        raise ValueError("ai_stock_watch_invalidated_event_evidence_incomplete")
    return {
        "invalidated": invalidated,
        "reason": reason or None,
        "evidence_time": evidence_time or None,
        "source_url": source_url or None,
    }


def build_ai_stock_watch_report(
    *,
    project_root: str | Path,
    symbols: Sequence[str],
    as_of_date: str,
    account_path: str | Path | None = None,
    event_states: Mapping[str, object] | None = None,
    min_samples: int = MIN_ANALOG_SAMPLES,
    commission: float | None = None,
    slippage: float | None = None,
) -> JsonDict:
    project = Path(project_root).resolve()
    normalized_symbols = sorted({str(symbol).strip().upper() for symbol in symbols if str(symbol).strip()})
    if any(_SYMBOL_PATTERN.fullmatch(symbol) is None for symbol in normalized_symbols):
        raise ValueError("ai_stock_watch_symbols_invalid")
    if min_samples < 10:
        raise ValueError("ai_stock_watch_min_samples_too_small")
    calendar_path = project / "trad_data" / "unified" / "trading_calendar.csv"
    open_dates = _load_open_calendar(calendar_path)
    if as_of_date not in set(open_dates):
        raise ValueError("ai_stock_watch_as_of_not_open_day")
    consumed_open_dates = [value for value in open_dates if value <= as_of_date]
    resolved_account = _resolve_account_path(project, as_of_date=as_of_date, account_path=account_path)
    holdings = _load_account_holdings(resolved_account, as_of_date=as_of_date)
    excluded = sorted(set(normalized_symbols) & holdings)
    watched = [symbol for symbol in normalized_symbols if symbol not in holdings]
    backtest = get_backtest_config()
    effective_commission = float(backtest.commission if commission is None else commission)
    effective_slippage = float(backtest.slippage if slippage is None else slippage)
    if effective_commission < 0.0 or effective_slippage < 0.0:
        raise ValueError("ai_stock_watch_cost_invalid")
    event_map = dict(event_states or {})
    items: JsonRows = []
    source_files: JsonRows = []
    partial = False
    for symbol in watched:
        path = project / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol" / f"{symbol}_stock_daily.csv"
        if not path.is_file():
            items.append({"symbol": symbol, "status": "unavailable", "reason": "stock_daily_missing", "automatic_buy": False})
            partial = True
            continue
        frame = _load_symbol_frame(path, symbol=symbol, as_of_date=as_of_date, open_dates=set(open_dates))
        adjusted = _build_adjusted_path(frame)
        event_state = _normalize_event_state(event_map.get(symbol))
        probabilities = _probability_report(
            adjusted,
            commission=effective_commission,
            slippage=effective_slippage,
            min_samples=min_samples,
        )
        zones = _price_zones(adjusted, event_state=event_state)
        status = "ready" if probabilities.get("status") == "ready" and zones.get("status") == "ready" else "partial"
        partial = partial or status != "ready"
        items.append(
            {
                "symbol": symbol,
                "status": status,
                "as_of_date": as_of_date,
                "bar_count": len(adjusted),
                "historical_probabilities": probabilities,
                "price_zones": zones,
                "automatic_buy": False,
            }
        )
        source_files.append(
            {
                "symbol": symbol,
                "path": path.relative_to(project).as_posix(),
                "sha256_through_as_of": _text_digest(frame.to_csv(index=False, lineterminator="\n")),
                "bar_count_through_as_of": len(frame),
                "window_start": str(frame.iloc[0]["trade_date"]),
                "window_end": str(frame.iloc[-1]["trade_date"]),
            }
        )
    return {
        "schema_version": STOCK_WATCH_SCHEMA_VERSION,
        "research_only": True,
        "automatic_buy": False,
        "status": "partial" if partial else "ready",
        "as_of_date": as_of_date,
        "watch_symbols": watched,
        "excluded_held_symbols": excluded,
        "holdings_mutual_exclusion_enforced": True,
        "items": items,
        "source_identity": {
            "trading_calendar": {
                "path": calendar_path.relative_to(project).as_posix(),
                "sha256_through_as_of": _text_digest("\n".join(consumed_open_dates) + "\n"),
                "open_date_count_through_as_of": len(consumed_open_dates),
            },
            "account_snapshot": {
                "path": _display_path(resolved_account, project=project),
                "sha256": _file_digest(resolved_account),
                "as_of_date": as_of_date,
            },
            "stock_daily": source_files,
            "cost_source": "config.backtest",
        },
    }


def run_ai_stock_watch_maintenance(
    *,
    project_root: str | Path,
    as_of_date: str,
    additions: Sequence[Mapping[str, object]] = (),
    account_path: str | Path | None = None,
    min_samples: int = MIN_ANALOG_SAMPLES,
    watch_root: str | Path | None = None,
) -> JsonDict:
    project = Path(project_root).resolve()
    resolved_watch_root = resolve_ai_stock_watch_root(
        project_root=project,
        watch_root=watch_root,
    )
    calendar_path = project / "trad_data" / "unified" / "trading_calendar.csv"
    open_dates = _load_open_calendar(calendar_path)
    if as_of_date not in open_dates:
        raise ValueError("ai_stock_watch_as_of_not_open_day")
    current_account = _resolve_account_path(
        project,
        as_of_date=as_of_date,
        account_path=account_path,
    )
    current_holdings = _load_account_holdings(current_account, as_of_date=as_of_date)
    current_index = open_dates.index(as_of_date)
    previous_date = open_dates[current_index - 1] if current_index > 0 else None
    previous_account_status = "not_applicable"
    exited_symbols: list[str] = []
    if previous_date is not None:
        previous_path = (
            resolved_watch_root.parent
            / "accounts"
            / "A"
            / "account_snapshot_history"
            / f"{previous_date}_account_snapshot.json"
        )
        if previous_path.is_file():
            previous_holdings = _load_account_holdings(previous_path, as_of_date=previous_date)
            exited_symbols = sorted(previous_holdings - current_holdings)
            previous_account_status = "ready"
        else:
            previous_account_status = "missing"
    exited_additions: JsonRows = [
        {"symbol": symbol, "source": "exited", "added_as_of": as_of_date}
        for symbol in exited_symbols
    ]
    store_path = resolved_watch_root / "watchlist.json"
    store = _load_watchlist_store(store_path)
    reconciled_store, removed_holdings = _reconcile_watchlist_store(
        store,
        as_of_date=as_of_date,
        holdings=current_holdings,
        additions=[*additions, *exited_additions],
    )
    raw_entries = reconciled_store.get("entries")
    if not isinstance(raw_entries, list):
        raise ValueError("ai_stock_watch_store_entries_invalid")
    symbols = [str(dict(value).get("symbol") or "") for value in raw_entries if isinstance(value, Mapping)]
    report = build_ai_stock_watch_report(
        project_root=project,
        symbols=symbols,
        as_of_date=as_of_date,
        account_path=current_account,
        min_samples=min_samples,
    )
    daily_root = resolved_watch_root / "daily" / as_of_date
    report_path = daily_root / "report.json"
    receipt_path = daily_root / "receipt.json"
    report_text = _json_text(report)
    receipt: JsonDict = {
        "schema_version": STOCK_WATCH_MAINTENANCE_RECEIPT_SCHEMA_VERSION,
        "research_only": True,
        "automatic_buy": False,
        "status": "completed" if report.get("status") == "ready" else "completed_with_partial_evidence",
        "as_of_date": as_of_date,
        "watchlist_store_path": store_path.relative_to(project).as_posix(),
        "watchlist_store_sha256": _json_digest(reconciled_store),
        "report_path": report_path.relative_to(project).as_posix(),
        "report_sha256": _json_digest(report),
        "watch_symbol_count": len(symbols),
        "newly_exited_symbols": exited_symbols,
        "removed_held_symbols": removed_holdings,
        "previous_open_date": previous_date,
        "previous_account_status": previous_account_status,
    }
    receipt_text = _json_text(receipt)
    _ensure_idempotent_output(report_path, report_text)
    _ensure_idempotent_output(receipt_path, receipt_text)
    _write_json(store_path, reconciled_store)
    if not report_path.exists():
        _write_json(report_path, report)
    if not receipt_path.exists():
        _write_json(receipt_path, receipt)
    return receipt


def resolve_latest_ai_stock_watch_date(*, project_root: str | Path) -> str | None:
    project = Path(project_root).resolve()
    calendar_path = project / "trad_data" / "unified" / "trading_calendar.csv"
    if not calendar_path.is_file():
        return None
    open_dates = set(_load_open_calendar(calendar_path))
    account_root = project / "ai_trading" / "runtime" / "accounts" / "A" / "account_snapshot_history"
    daily_root = project / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    if not account_root.is_dir() or not daily_root.is_dir():
        return None
    account_dates = {
        match.group(1)
        for path in account_root.glob("*_account_snapshot.json")
        if (match := re.fullmatch(r"(\d{4}-\d{2}-\d{2})_account_snapshot\.json", path.name))
    }
    daily_dates = {
        f"{value[:4]}-{value[4:6]}-{value[6:8]}"
        for path in daily_root.glob("*_stock_daily.csv")
        if (match := re.fullmatch(r"(\d{8})_stock_daily\.csv", path.name))
        for value in [match.group(1)]
    }
    for candidate in sorted(open_dates & account_dates & daily_dates, reverse=True):
        account_path = account_root / f"{candidate}_account_snapshot.json"
        daily_path = daily_root / f"{candidate.replace('-', '')}_stock_daily.csv"
        try:
            _load_account_holdings(account_path, as_of_date=candidate)
            dates = pd.read_csv(daily_path, usecols=["trade_date"])["trade_date"]
        except (OSError, ValueError, KeyError, pd.errors.ParserError):
            continue
        normalized = pd.to_datetime(dates, errors="coerce").dt.strftime("%Y-%m-%d")
        if not normalized.empty and normalized.notna().all() and set(normalized) == {candidate}:
            return candidate
    return None


def run_latest_ai_stock_watch_maintenance(
    *,
    project_root: str | Path,
    additions: Sequence[Mapping[str, object]] = (),
    min_samples: int = MIN_ANALOG_SAMPLES,
    watch_root: str | Path | None = None,
) -> JsonDict:
    project = Path(project_root).resolve()
    resolved_watch_root = resolve_ai_stock_watch_root(
        project_root=project,
        watch_root=watch_root,
    )
    as_of_date = resolve_latest_ai_stock_watch_date(project_root=project)
    if as_of_date is None:
        return {
            "schema_version": STOCK_WATCH_MAINTENANCE_RECEIPT_SCHEMA_VERSION,
            "research_only": True,
            "automatic_buy": False,
            "status": "idle",
            "as_of_date": None,
            "reason": "no_common_complete_trading_day",
        }
    store_path = resolved_watch_root / "watchlist.json"
    store = _load_watchlist_store(store_path)
    last_reconciled = str(store.get("last_reconciled_as_of") or "")
    if last_reconciled and last_reconciled > as_of_date:
        return {
            "schema_version": STOCK_WATCH_MAINTENANCE_RECEIPT_SCHEMA_VERSION,
            "research_only": True,
            "automatic_buy": False,
            "status": "idle",
            "as_of_date": as_of_date,
            "reason": "no_new_common_complete_trading_day",
            "last_reconciled_as_of": last_reconciled,
        }
    return run_ai_stock_watch_maintenance(
        project_root=project,
        as_of_date=as_of_date,
        additions=additions,
        min_samples=min_samples,
        watch_root=resolved_watch_root,
    )


__all__ = [
    "MIN_ANALOG_SAMPLES",
    "STOCK_WATCH_HORIZONS",
    "STOCK_WATCH_MAINTENANCE_RECEIPT_SCHEMA_VERSION",
    "STOCK_WATCH_METHOD_VERSION",
    "STOCK_WATCH_SCHEMA_VERSION",
    "STOCK_WATCH_SOURCES",
    "STOCK_WATCH_STORE_SCHEMA_VERSION",
    "resolve_ai_stock_watch_root",
    "build_ai_stock_watch_report",
    "resolve_latest_ai_stock_watch_date",
    "run_ai_stock_watch_maintenance",
    "run_latest_ai_stock_watch_maintenance",
]

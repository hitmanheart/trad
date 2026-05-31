"""
文件路径：zservices/preflight/distribution_s_track_selector_compare_service.py
文件名：distribution_s_track_selector_compare_service.py
文件职责：
- 为 `fix-yj-1 -> P2-S1` 生成 research-only 的 selector 候选降权对照结果；
- 读取 `distribution_risk_fact + stock_selection_history + 本地 stock_daily`，对候选做只读剔除/软降权对照；
- 产出 `runtime_data/research/distribution_s_track/` latest + history，不接正式 selector 主链。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from config import unified_config_v2 as unified_config
from share.utils.stock_selection_supervised_features import build_open_to_open_return_label
from zservices.preflight.distribution_risk_shared_loader import (
    iso_to_compact,
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_s_track_selector_compare_v1"
PRODUCER_VERSION = "distribution_s_track_selector_compare_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_s_track"
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_HISTORY_KEEP = 30
DEFAULT_HORIZON_DAYS = 5
DEFAULT_ENTRY_DELAY_DAYS = 1
_RISK_DROP_LEVELS = {"high", "critical"}
_RISK_WEIGHT_BY_LEVEL = {
    "critical": 0.0,
    "high": 0.5,
    "medium": 0.75,
}
_DEFAULT_RISK_WEIGHT = 1.0


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _mean_or_none(values: list[float | None]) -> float | None:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None
    return float(sum(valid) / len(valid))


def _weighted_return_mean_or_none(rows: list[tuple[float | None, float]]) -> float | None:
    weighted_total = 0.0
    total_weight = 0.0
    for return_value, raw_weight in rows:
        if return_value is None:
            continue
        weight = float(raw_weight)
        if weight <= 0.0:
            continue
        weighted_total += float(return_value) * weight
        total_weight += weight
    if total_weight <= 0.0:
        return None
    return float(weighted_total / total_weight)


def _delta_or_none(base: float | None, adjusted: float | None) -> float | None:
    if base is None or adjusted is None:
        return None
    return float(adjusted - base)


def _resolve_risk_weight(risk_level: str) -> float:
    return float(_RISK_WEIGHT_BY_LEVEL.get(str(risk_level or "").lower(), _DEFAULT_RISK_WEIGHT))


def _dedup_keep_order(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = str(raw or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _resolve_selection_snapshot(
    *,
    runtime_root: Path,
    as_of_date: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    hist_dir = runtime_root / "stock_selection_history"
    target_date = normalize_iso_date(as_of_date)
    if target_date:
        exact = hist_dir / f"{target_date}_stock_selection_by_trader.json"
        payload = try_read_json(exact)
        if isinstance(payload, dict):
            return payload, exact.as_posix()
    latest = try_read_json(runtime_root / "stock_selection_by_trader.json")
    if isinstance(latest, dict):
        return latest, (runtime_root / "stock_selection_by_trader.json").as_posix()
    if hist_dir.exists():
        candidates = sorted(hist_dir.glob("*_stock_selection_by_trader.json"))
        if candidates:
            payload = try_read_json(candidates[-1])
            if isinstance(payload, dict):
                return payload, candidates[-1].as_posix()
    return None, None


def _resolve_fact_map(
    *,
    runtime_root: Path,
    as_of_date: str | None,
) -> tuple[dict[str, dict[str, Any]], str | None]:
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date=as_of_date,
    )
    fact_map = payload.get("fact_map") if isinstance(payload, dict) and isinstance(payload.get("fact_map"), dict) else {}
    return {str(k): dict(v) for k, v in fact_map.items() if isinstance(v, dict)}, path


def _collect_selected_symbols_by_trader(selection_snapshot: dict[str, Any] | None) -> dict[str, list[str]]:
    root = (
        selection_snapshot.get("stock_selection_by_trader")
        if isinstance(selection_snapshot, dict) and isinstance(selection_snapshot.get("stock_selection_by_trader"), dict)
        else {}
    )
    out: dict[str, list[str]] = {}
    for trader, payload in root.items():
        if not isinstance(payload, dict):
            continue
        selected = payload.get("selected_symbols") if isinstance(payload.get("selected_symbols"), list) else []
        out[str(trader)] = _dedup_keep_order([str(item) for item in selected if str(item or "").strip()])
    return out


def _resolve_stock_daily_dir(repo_root: Path) -> Path:
    return repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"


def _resolve_forward_trade_dates(*, repo_root: Path, as_of_date: str, required_days: int) -> list[str]:
    daily_dir = _resolve_stock_daily_dir(repo_root)
    target = iso_to_compact(as_of_date)
    if not target or not daily_dir.exists():
        return []
    available = sorted(
        [
            path.name[:8]
            for path in daily_dir.glob("*_stock_daily.csv")
            if len(path.name) >= 8 and path.name[:8].isdigit()
        ]
    )
    if target not in available:
        return []
    idx = available.index(target)
    return available[idx : idx + max(1, int(required_days))]


def _load_symbol_ohlcv_df(
    *,
    repo_root: Path,
    symbol: str,
    as_of_date: str,
    required_days: int,
    day_cache: dict[str, pd.DataFrame],
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    daily_dir = _resolve_stock_daily_dir(repo_root)
    for day in _resolve_forward_trade_dates(repo_root=repo_root, as_of_date=as_of_date, required_days=required_days):
        if day not in day_cache:
            path = daily_dir / f"{day}_stock_daily.csv"
            if path.exists():
                try:
                    day_cache[day] = pd.read_csv(
                        path,
                        usecols=["trade_date", "symbol", "open", "high", "low", "close"],
                    )
                except (OSError, ValueError, pd.errors.ParserError):
                    day_cache[day] = pd.DataFrame()
            else:
                day_cache[day] = pd.DataFrame()
        daily_df = day_cache.get(day)
        if daily_df is None or daily_df.empty or "symbol" not in daily_df.columns:
            continue
        part = daily_df[daily_df["symbol"].astype(str) == str(symbol)].copy()
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    return out


def _calc_symbol_future_return(
    *,
    repo_root: Path,
    symbol: str,
    as_of_date: str,
    horizon_days: int,
    entry_delay_days: int,
    commission: float,
    slippage: float,
    day_cache: dict[str, pd.DataFrame],
) -> float | None:
    required_days = 1 + int(entry_delay_days) + int(horizon_days)
    ohlcv_df = _load_symbol_ohlcv_df(
        repo_root=repo_root,
        symbol=symbol,
        as_of_date=as_of_date,
        required_days=required_days,
        day_cache=day_cache,
    )
    if ohlcv_df.empty:
        return None
    return build_open_to_open_return_label(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        entry_delay_days=int(entry_delay_days),
        horizon_days=int(horizon_days),
        commission=float(commission),
        slippage=float(slippage),
    )


def _resolve_costs() -> tuple[float, float]:
    bt = unified_config.get_backtest_config()
    return float(bt.commission), float(bt.slippage)


def generate_distribution_s_track_selector_compare(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    as_of_date: str | None = None,
    watch_list_symbols: list[str] | None = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    entry_delay_days: int = DEFAULT_ENTRY_DELAY_DAYS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    repo_root_path = Path(repo_root)
    out_last = output_root_path / "distribution_s_track_selector_compare_last.json"
    out_hist_dir = output_root_path / "distribution_s_track_selector_compare_history"
    target_date = normalize_iso_date(as_of_date)

    selection_snapshot, selection_path = _resolve_selection_snapshot(
        runtime_root=runtime_root_path,
        as_of_date=target_date,
    )
    fact_map, fact_path = _resolve_fact_map(
        runtime_root=runtime_root_path,
        as_of_date=target_date,
    )

    selected_by_trader = _collect_selected_symbols_by_trader(selection_snapshot)
    snapshot_date = normalize_iso_date(
        (selection_snapshot or {}).get("as_of_date")
        or (selection_snapshot or {}).get("trade_date")
        or target_date
    )
    effective_date = target_date or snapshot_date

    if not effective_date or not selected_by_trader:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": utc_now_iso(),
            "status": "missing_selection_snapshot",
            "track_id": "s_track",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "as_of_date": effective_date,
            "input_sources": {
                "stock_selection_snapshot": selection_path,
                "distribution_risk_fact": fact_path,
            },
            "summary": {
                "trader_count": 0,
                "baseline_candidate_count": 0,
                "adjusted_candidate_count": 0,
                "dropped_high_risk_count": 0,
                "risk_downweighted_symbol_count": 0,
                "downweighted_candidate_count": 0,
                "downweighted_effective_candidate_count": 0.0,
                "baseline_future_return_5d_mean": None,
                "adjusted_future_return_5d_mean": None,
                "downweighted_future_return_5d_mean": None,
                "delta_future_return_5d_mean": None,
                "delta_downweighted_vs_baseline_future_return_5d_mean": None,
            },
            "by_trader": {},
            "artifacts": {},
        }
        if write:
            payload["artifacts"] = {
                "last_path": out_last.as_posix(),
                "history_dir": out_hist_dir.as_posix(),
            }
            hist_name = f"{effective_date or 'unknown'}__{utc_now_stamp()}.json"
            safe_write_json(out_last, payload)
            safe_write_json(out_hist_dir / hist_name, payload)
            prune_history(out_hist_dir, int(history_keep))
        return payload

    explicit_watch = _dedup_keep_order([str(item) for item in (watch_list_symbols or []) if str(item or "").strip()])
    watch_set = set(explicit_watch)
    commission, slippage = _resolve_costs()
    day_cache: dict[str, pd.DataFrame] = {}
    trader_rows: dict[str, Any] = {}
    baseline_all_returns: list[float | None] = []
    adjusted_all_returns: list[float | None] = []
    dropped_all_returns: list[float | None] = []
    downweighted_all_returns: list[tuple[float | None, float]] = []
    baseline_total = 0
    adjusted_total = 0
    dropped_total = 0
    risk_downweighted_total = 0
    downweighted_effective_total = 0.0

    for trader, baseline_symbols_raw in selected_by_trader.items():
        baseline_symbols = (
            [symbol for symbol in baseline_symbols_raw if symbol in watch_set]
            if explicit_watch
            else list(baseline_symbols_raw)
        )
        if not baseline_symbols:
            continue

        dropped_symbols: list[str] = []
        adjusted_symbols: list[str] = []
        risk_rows: list[dict[str, Any]] = []
        baseline_returns: list[float | None] = []
        adjusted_returns: list[float | None] = []
        dropped_returns: list[float | None] = []
        downweighted_returns: list[tuple[float | None, float]] = []
        risk_downweighted_count = 0
        downweighted_effective_count = 0.0

        for symbol in baseline_symbols:
            fact = fact_map.get(symbol) if isinstance(fact_map.get(symbol), dict) else {}
            risk_level = str(fact.get("risk_level") or "low").lower()
            risk_score = _coerce_float(fact.get("risk_score"))
            risk_weight = _resolve_risk_weight(risk_level)
            future_ret = _calc_symbol_future_return(
                repo_root=repo_root_path,
                symbol=symbol,
                as_of_date=effective_date,
                horizon_days=int(horizon_days),
                entry_delay_days=int(entry_delay_days),
                commission=float(commission),
                slippage=float(slippage),
                day_cache=day_cache,
            )
            baseline_returns.append(future_ret)
            downweighted_returns.append((future_ret, risk_weight))
            downweighted_effective_count += risk_weight
            if risk_weight < 1.0:
                risk_downweighted_count += 1
            risk_rows.append(
                {
                    "symbol": symbol,
                    "risk_level": risk_level,
                    "risk_score": risk_score,
                    "risk_weight": risk_weight,
                    "future_return_5d_after_fee": future_ret,
                }
            )
            if risk_level in _RISK_DROP_LEVELS:
                dropped_symbols.append(symbol)
                dropped_returns.append(future_ret)
            else:
                adjusted_symbols.append(symbol)
                adjusted_returns.append(future_ret)

        baseline_total += len(baseline_symbols)
        adjusted_total += len(adjusted_symbols)
        dropped_total += len(dropped_symbols)
        risk_downweighted_total += risk_downweighted_count
        downweighted_effective_total += downweighted_effective_count
        baseline_all_returns.extend(baseline_returns)
        adjusted_all_returns.extend(adjusted_returns)
        dropped_all_returns.extend(dropped_returns)
        downweighted_all_returns.extend(downweighted_returns)
        baseline_mean = _mean_or_none(baseline_returns)
        adjusted_mean = _mean_or_none(adjusted_returns)
        downweighted_mean = _weighted_return_mean_or_none(downweighted_returns)

        trader_rows[str(trader)] = {
            "baseline_symbols": baseline_symbols,
            "adjusted_symbols": adjusted_symbols,
            "dropped_high_risk_symbols": dropped_symbols,
            "risk_rows": risk_rows,
            "baseline_candidate_count": int(len(baseline_symbols)),
            "adjusted_candidate_count": int(len(adjusted_symbols)),
            "dropped_high_risk_count": int(len(dropped_symbols)),
            "risk_downweighted_symbol_count": int(risk_downweighted_count),
            "downweighted_candidate_count": int(len(baseline_symbols)),
            "downweighted_effective_candidate_count": float(downweighted_effective_count),
            "baseline_future_return_5d_mean": baseline_mean,
            "adjusted_future_return_5d_mean": adjusted_mean,
            "dropped_high_risk_future_return_5d_mean": _mean_or_none(dropped_returns),
            "downweighted_future_return_5d_mean": downweighted_mean,
            "delta_future_return_5d_mean": _delta_or_none(baseline_mean, adjusted_mean),
            "delta_downweighted_vs_baseline_future_return_5d_mean": _delta_or_none(
                baseline_mean,
                downweighted_mean,
            ),
        }

    baseline_mean_all = _mean_or_none(baseline_all_returns)
    adjusted_mean_all = _mean_or_none(adjusted_all_returns)
    downweighted_mean_all = _weighted_return_mean_or_none(downweighted_all_returns)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if trader_rows else "empty_trader_rows",
        "track_id": "s_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "as_of_date": effective_date,
        "selection_scope": {
            "watch_list_mode": "explicit_watch_list" if explicit_watch else "selection_snapshot_only",
            "watch_list_symbols": explicit_watch,
            "risk_drop_levels": sorted(_RISK_DROP_LEVELS),
            "risk_downweight_policy": {
                "critical": 0.0,
                "high": 0.5,
                "medium": 0.75,
                "low_or_unknown": 1.0,
            },
            "horizon_days": int(horizon_days),
            "entry_delay_days": int(entry_delay_days),
        },
        "input_sources": {
            "stock_selection_snapshot": selection_path,
            "distribution_risk_fact": fact_path,
            "stock_daily_root": _resolve_stock_daily_dir(repo_root_path).as_posix(),
        },
        "cost_model": {
            "commission": float(commission),
            "slippage": float(slippage),
            "source": "ssot(config.backtest)",
        },
        "summary": {
            "trader_count": int(len(trader_rows)),
            "baseline_candidate_count": int(baseline_total),
            "adjusted_candidate_count": int(adjusted_total),
            "dropped_high_risk_count": int(dropped_total),
            "risk_downweighted_symbol_count": int(risk_downweighted_total),
            "downweighted_candidate_count": int(baseline_total),
            "downweighted_effective_candidate_count": float(downweighted_effective_total),
            "baseline_future_return_5d_mean": baseline_mean_all,
            "adjusted_future_return_5d_mean": adjusted_mean_all,
            "dropped_high_risk_future_return_5d_mean": _mean_or_none(dropped_all_returns),
            "downweighted_future_return_5d_mean": downweighted_mean_all,
            "delta_future_return_5d_mean": _delta_or_none(baseline_mean_all, adjusted_mean_all),
            "delta_downweighted_vs_baseline_future_return_5d_mean": _delta_or_none(
                baseline_mean_all,
                downweighted_mean_all,
            ),
        },
        "by_trader": trader_rows,
        "artifacts": {},
    }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        hist_name = f"{effective_date or 'unknown'}__{utc_now_stamp()}.json"
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / hist_name, payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_ENTRY_DELAY_DAYS",
    "DEFAULT_HORIZON_DAYS",
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_s_track_selector_compare",
]

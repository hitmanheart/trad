"""
文件路径：zservices/preflight/distribution_d_track_exit_compare_service.py
文件名：distribution_d_track_exit_compare_service.py
文件职责：
- 为 `fix-yj-1 -> P2-D1` 生成 research-only 的 held/exit 风险解释与候选排序对照；
- 读取 `distribution_risk_fact + account_snapshot + stock_selection_history + 本地 stock_daily`；
- 产出 `runtime_data/research/distribution_d_track/` latest + history，不接正式卖出执行链。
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

SCHEMA_VERSION = "distribution_d_track_exit_compare_v2"
PRODUCER_VERSION = "distribution_d_track_exit_compare_service_v2"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_d_track"
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_HISTORY_KEEP = 30
DEFAULT_HORIZON_DAYS = 5
DEFAULT_ENTRY_DELAY_DAYS = 1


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
    valid = [float(item) for item in values if item is not None]
    if not valid:
        return None
    return float(sum(valid) / len(valid))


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


def _resolve_account_snapshot(
    *,
    runtime_root: Path,
    as_of_date: str | None,
    account_snapshot_root: str | Path | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    hist_dir = _resolve_account_snapshot_history_dir(
        runtime_root=runtime_root,
        account_snapshot_root=account_snapshot_root,
    )
    target_date = normalize_iso_date(as_of_date)
    if target_date:
        hist_path = hist_dir / f"{target_date}_account_snapshot.json"
        payload = try_read_json(hist_path)
        if isinstance(payload, dict):
            return payload, hist_path.as_posix()
    accounting_root = hist_dir.parent if hist_dir.name == "account_snapshot_history" else hist_dir
    last_candidates = [
        accounting_root / "account_snapshot_last.json",
        runtime_root / "accounting" / "account_snapshot_last.json",
    ]
    for last_path in last_candidates:
        payload = try_read_json(last_path)
        if isinstance(payload, dict):
            return payload, last_path.as_posix()
    latest_hist = sorted(hist_dir.glob("*_account_snapshot.json"))
    if latest_hist:
        payload = try_read_json(latest_hist[-1])
        if isinstance(payload, dict):
            return payload, latest_hist[-1].as_posix()
    return None, None


def _resolve_account_snapshot_history_dir(
    *,
    runtime_root: Path,
    account_snapshot_root: str | Path | None,
) -> Path:
    text = str(account_snapshot_root or "").strip()
    if not text:
        return runtime_root / "accounting" / "account_snapshot_history"
    root = Path(text)
    if root.name == "account_snapshot_history":
        return root
    candidate = root / "account_snapshot_history"
    if candidate.exists():
        return candidate
    return root


def _collect_selected_by_symbol(selection_snapshot: dict[str, Any] | None) -> dict[str, list[str]]:
    root = (
        selection_snapshot.get("stock_selection_by_trader")
        if isinstance(selection_snapshot, dict) and isinstance(selection_snapshot.get("stock_selection_by_trader"), dict)
        else {}
    )
    selected_by_symbol: dict[str, list[str]] = {}
    for trader, payload in root.items():
        if not isinstance(payload, dict):
            continue
        selected = payload.get("selected_symbols") if isinstance(payload.get("selected_symbols"), list) else []
        for symbol in selected:
            clean_symbol = str(symbol or "").strip()
            if not clean_symbol:
                continue
            rows = selected_by_symbol.setdefault(clean_symbol, [])
            if str(trader) not in rows:
                rows.append(str(trader))
    return selected_by_symbol


def _collect_account_positions(account_snapshot: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    positions = account_snapshot.get("positions") if isinstance(account_snapshot, dict) and isinstance(account_snapshot.get("positions"), dict) else {}
    out: dict[str, dict[str, Any]] = {}
    for symbol, payload in positions.items():
        if isinstance(payload, dict):
            out[str(symbol)] = dict(payload)
        elif payload is not None:
            out[str(symbol)] = {"shares": payload}
    return out


def _resolve_watch_symbols(
    *,
    explicit_watch_list: list[str],
    selected_by_symbol: dict[str, list[str]],
    account_positions: dict[str, dict[str, Any]],
) -> tuple[list[str], str]:
    if explicit_watch_list:
        return explicit_watch_list, "explicit_watch_list"
    return _dedup_keep_order(list(account_positions.keys()) + list(selected_by_symbol.keys())), "account_plus_selection"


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
    return pd.concat(frames, ignore_index=True)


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


def _medium_reduce_hint(*, risk_score: float | None, confidence_score: float | None) -> dict[str, Any]:
    score = float(risk_score) if risk_score is not None else None
    confidence = float(confidence_score) if confidence_score is not None else 0.0
    reasons: list[str] = []
    if confidence >= 0.5:
        reasons.append("medium_confidence_score_ge_0_5")
    if score is not None and score >= 45.0 and confidence >= 0.35:
        reasons.append("medium_risk_score_ge_45_with_confidence_ge_0_35")
    hint_level = "reduce_hint" if reasons else "observe_only"
    return {
        "hint_level": hint_level,
        "reasons": reasons,
        "threshold_note": (
            "research_only: medium held rows are reduce hints only when confidence_score>=0.5 "
            "or risk_score>=45 with confidence_score>=0.35"
        ),
    }


def _suggested_action(
    *,
    risk_level: str,
    has_position: bool,
    risk_score: float | None,
    confidence_score: float | None,
) -> str:
    level = str(risk_level or "low")
    if has_position and level == "critical":
        return "held_exit_candidate"
    if has_position and level == "high":
        return "held_reduce_candidate"
    if has_position and level == "medium":
        hint = _medium_reduce_hint(risk_score=risk_score, confidence_score=confidence_score)
        if str(hint.get("hint_level") or "") == "reduce_hint":
            return "held_reduce_candidate"
    return "observe"


def generate_distribution_d_track_exit_compare(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    as_of_date: str | None = None,
    account_snapshot_root: str | Path | None = None,
    watch_list_symbols: list[str] | None = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    entry_delay_days: int = DEFAULT_ENTRY_DELAY_DAYS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    repo_root_path = Path(repo_root)
    out_last = output_root_path / "distribution_d_track_exit_compare_last.json"
    out_hist_dir = output_root_path / "distribution_d_track_exit_compare_history"
    target_date = normalize_iso_date(as_of_date)

    selection_snapshot, selection_path = _resolve_selection_snapshot(
        runtime_root=runtime_root_path,
        as_of_date=target_date,
    )
    account_snapshot, account_path = _resolve_account_snapshot(
        runtime_root=runtime_root_path,
        as_of_date=target_date,
        account_snapshot_root=account_snapshot_root,
    )
    snapshot_date = normalize_iso_date(
        (selection_snapshot or {}).get("as_of_date")
        or (account_snapshot or {}).get("as_of_date")
        or target_date
    )
    effective_date = target_date or snapshot_date
    explicit_watch = _dedup_keep_order([str(item) for item in (watch_list_symbols or []) if str(item or "").strip()])
    selected_by_symbol = _collect_selected_by_symbol(selection_snapshot)
    account_positions = _collect_account_positions(account_snapshot)
    watch_symbols, watch_mode = _resolve_watch_symbols(
        explicit_watch_list=explicit_watch,
        selected_by_symbol=selected_by_symbol,
        account_positions=account_positions,
    )
    fact_map, fact_path = _resolve_fact_map(
        runtime_root=runtime_root_path,
        as_of_date=effective_date,
    )

    if not effective_date or not watch_symbols:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": utc_now_iso(),
            "status": "missing_watch_scope",
            "track_id": "d_track",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "as_of_date": effective_date,
            "input_sources": {
                "stock_selection_snapshot": selection_path,
                "account_snapshot": account_path,
                "account_snapshot_root": str(account_snapshot_root or "").replace("\\", "/"),
                "distribution_risk_fact": fact_path,
            },
            "summary": {
                "watch_list_count": 0,
                "held_symbol_count": 0,
                "held_exit_candidate_count": 0,
                "held_reduce_candidate_count": 0,
                "medium_held_reduce_hint_count": 0,
                "medium_held_observe_only_count": 0,
            },
            "symbol_rows": [],
            "artifacts": {},
        }
        if write:
            payload["artifacts"] = {
                "last_path": out_last.as_posix(),
                "history_dir": out_hist_dir.as_posix(),
            }
            safe_write_json(out_last, payload)
            safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
            prune_history(out_hist_dir, int(history_keep))
        return payload

    commission, slippage = _resolve_costs()
    day_cache: dict[str, pd.DataFrame] = {}
    rows: list[dict[str, Any]] = []
    exit_returns: list[float | None] = []
    observe_returns: list[float | None] = []

    for symbol in watch_symbols:
        fact = fact_map.get(symbol) if isinstance(fact_map.get(symbol), dict) else {}
        if not fact:
            continue
        position = account_positions.get(symbol) if isinstance(account_positions.get(symbol), dict) else {}
        shares_total = max(
            0.0,
            float(
                _coerce_float(position.get("shares_total"))
                or _coerce_float(position.get("shares"))
                or 0.0
            ),
        )
        has_position = shares_total > 0.0
        risk_level = str(fact.get("risk_level") or "low")
        risk_score = _coerce_float(fact.get("risk_score"))
        confidence_score = _coerce_float(fact.get("confidence_score"))
        medium_hint = (
            _medium_reduce_hint(risk_score=risk_score, confidence_score=confidence_score)
            if has_position and risk_level == "medium"
            else {
                "hint_level": "not_applicable",
                "reasons": [],
                "threshold_note": "",
            }
        )
        action = _suggested_action(
            risk_level=risk_level,
            has_position=has_position,
            risk_score=risk_score,
            confidence_score=confidence_score,
        )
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
        row = {
            "symbol": symbol,
            "has_position": has_position,
            "shares_total": float(shares_total),
            "sellable_shares": float(_coerce_float(position.get("sellable_shares")) or shares_total),
            "risk_level": risk_level,
            "risk_score": risk_score,
            "confidence_level": str(fact.get("confidence_level") or "low"),
            "confidence_score": confidence_score,
            "selected_by_traders": list(selected_by_symbol.get(symbol) or []),
            "suggested_research_action": action,
            "medium_held_research_hint": medium_hint,
            "future_return_5d_after_fee": future_ret,
            "hit_reasons": [str(item) for item in list(fact.get("hit_reasons") or []) if str(item or "").strip()],
            "source_dates": dict(fact.get("source_dates") or {}) if isinstance(fact.get("source_dates"), dict) else {},
        }
        rows.append(row)
        if action in {"held_exit_candidate", "held_reduce_candidate"}:
            exit_returns.append(future_ret)
        else:
            observe_returns.append(future_ret)

    action_priority = {
        "held_exit_candidate": 0,
        "held_reduce_candidate": 1,
        "observe": 2,
    }
    rows = sorted(
        rows,
        key=lambda row: (
            action_priority.get(str(row.get("suggested_research_action") or "observe"), 9),
            -float(_coerce_float(row.get("risk_score")) or 0.0),
            str(row.get("symbol") or ""),
        ),
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if rows else "empty_symbol_rows",
        "track_id": "d_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "as_of_date": effective_date,
        "selection_scope": {
            "watch_list_mode": watch_mode,
            "watch_list_symbols": explicit_watch,
            "horizon_days": int(horizon_days),
            "entry_delay_days": int(entry_delay_days),
        },
        "input_sources": {
            "stock_selection_snapshot": selection_path,
            "account_snapshot": account_path,
            "account_snapshot_root": str(account_snapshot_root or "").replace("\\", "/"),
            "distribution_risk_fact": fact_path,
            "stock_daily_root": _resolve_stock_daily_dir(repo_root_path).as_posix(),
        },
        "summary": {
            "watch_list_count": int(len(watch_symbols)),
            "held_symbol_count": int(sum(1 for row in rows if bool(row.get("has_position")))),
            "held_exit_candidate_count": int(sum(1 for row in rows if row.get("suggested_research_action") == "held_exit_candidate")),
            "held_reduce_candidate_count": int(sum(1 for row in rows if row.get("suggested_research_action") == "held_reduce_candidate")),
            "medium_held_reduce_hint_count": int(
                sum(
                    1
                    for row in rows
                    if row.get("risk_level") == "medium"
                    and bool(row.get("has_position"))
                    and isinstance(row.get("medium_held_research_hint"), dict)
                    and row["medium_held_research_hint"].get("hint_level") == "reduce_hint"
                )
            ),
            "medium_held_observe_only_count": int(
                sum(
                    1
                    for row in rows
                    if row.get("risk_level") == "medium"
                    and bool(row.get("has_position"))
                    and isinstance(row.get("medium_held_research_hint"), dict)
                    and row["medium_held_research_hint"].get("hint_level") == "observe_only"
                )
            ),
            "exit_like_future_return_5d_mean": _mean_or_none(exit_returns),
            "observe_future_return_5d_mean": _mean_or_none(observe_returns),
            "delta_future_return_5d_mean": (
                None
                if _mean_or_none(exit_returns) is None or _mean_or_none(observe_returns) is None
                else float(_mean_or_none(exit_returns) - _mean_or_none(observe_returns))
            ),
        },
        "symbol_rows": rows,
        "formal_consumers": [],
        "ready_for_formal_execution": False,
        "must_not_read_as": [
            "formal_sell_order",
            "formal_exit_gate",
            "formal_position_reduction",
            "formal_held_override",
        ],
        "artifacts": {},
    }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_ENTRY_DELAY_DAYS",
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_HORIZON_DAYS",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_d_track_exit_compare",
]

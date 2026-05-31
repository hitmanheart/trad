"""
文件路径：zservices/preflight/distribution_t_track_long_window_eval_service.py
文件名：distribution_t_track_long_window_eval_service.py
文件职责：
- 为 `fix-yj-1 -> P2-T1 / P5-M1` 生成 T轨 research-only 长窗评估摘要；
- 读取 `distribution_plan_adjustment_history + baseline/final plans + 本地 stock_daily`，评估修订命中票的 5日后验效果；
- 只写 `runtime_data/research/distribution_t_track/` latest + history，不接正式 default 切换。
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
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_t_track_long_window_eval_v1"
PRODUCER_VERSION = "distribution_t_track_long_window_eval_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_t_track"
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_HISTORY_KEEP = 30
DEFAULT_HORIZON_DAYS = 5
DEFAULT_ENTRY_DELAY_DAYS = 1
DEFAULT_MAX_WINDOWS = 120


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


def _append_unique(items: list[str], value: str) -> None:
    text = str(value or "").strip()
    if not text or text in items:
        return
    items.append(text)


def _resolve_costs() -> tuple[float, float]:
    bt = unified_config.get_backtest_config()
    return float(bt.commission), float(bt.slippage)


def _resolve_stock_daily_dir(repo_root: Path) -> Path:
    return repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"


def _list_available_trade_days(repo_root: Path) -> list[str]:
    daily_dir = _resolve_stock_daily_dir(repo_root)
    if not daily_dir.exists():
        return []
    return sorted(
        [
            path.name[:8]
            for path in daily_dir.glob("*_stock_daily.csv")
            if len(path.name) >= 8 and path.name[:8].isdigit()
        ]
    )


def _resolve_forward_trade_dates(
    *,
    repo_root: Path,
    as_of_date: str,
    required_days: int,
    available_days: list[str] | None,
) -> list[str]:
    target = iso_to_compact(as_of_date)
    available = list(available_days or [])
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
    available_days: list[str] | None,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    daily_dir = _resolve_stock_daily_dir(repo_root)
    for day in _resolve_forward_trade_dates(
        repo_root=repo_root,
        as_of_date=as_of_date,
        required_days=required_days,
        available_days=available_days,
    ):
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
    available_days: list[str] | None,
) -> float | None:
    required_days = 1 + int(entry_delay_days) + int(horizon_days)
    ohlcv_df = _load_symbol_ohlcv_df(
        repo_root=repo_root,
        symbol=symbol,
        as_of_date=as_of_date,
        required_days=required_days,
        day_cache=day_cache,
        available_days=available_days,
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


def _resolve_plan_path(repo_root: Path, raw_path: str | None) -> Path | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    path = Path(text)
    if path.exists():
        return path
    candidate = repo_root / path
    return candidate if candidate.exists() else None


def _signals_by_symbol(plan_payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    signals = plan_payload.get("signals") if isinstance(plan_payload, dict) and isinstance(plan_payload.get("signals"), list) else []
    out: dict[str, dict[str, Any]] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        out[symbol] = dict(row)
    return out


def _load_adjustment_history_rows(
    *,
    runtime_root: Path,
    as_of_date: str | None,
    max_windows: int,
) -> list[tuple[str, dict[str, Any], str]]:
    hist_dir = runtime_root / "distribution_plan_adjustment_history"
    rows_by_date: dict[str, tuple[str, dict[str, Any], str]] = {}
    target_date = normalize_iso_date(as_of_date)
    if not hist_dir.exists():
        return []
    for path in sorted(hist_dir.glob("*.json"), key=lambda item: item.stat().st_mtime_ns):
        payload = try_read_json(path)
        if not isinstance(payload, dict):
            continue
        payload_date = normalize_iso_date(payload.get("as_of_date") or path.name.split("__", 1)[0])
        if target_date and payload_date and payload_date > target_date:
            continue
        if payload_date:
            rows_by_date[payload_date] = (payload_date, payload, path.as_posix())
    rows = sorted(rows_by_date.values(), key=lambda item: item[0] or "")
    if int(max_windows) > 0:
        rows = rows[-int(max_windows) :]
    return rows


def generate_distribution_t_track_long_window_eval(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    as_of_date: str | None = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    entry_delay_days: int = DEFAULT_ENTRY_DELAY_DAYS,
    max_windows: int = DEFAULT_MAX_WINDOWS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    repo_root_path = Path(repo_root)
    out_last = output_root_path / "distribution_t_track_long_window_eval_last.json"
    out_hist_dir = output_root_path / "distribution_t_track_long_window_eval_history"

    commission, slippage = _resolve_costs()
    history_rows = _load_adjustment_history_rows(
        runtime_root=runtime_root_path,
        as_of_date=as_of_date,
        max_windows=int(max_windows),
    )
    day_cache: dict[str, pd.DataFrame] = {}
    available_days = _list_available_trade_days(repo_root_path)
    window_rows: list[dict[str, Any]] = []
    delta_returns: list[float | None] = []
    baseline_plan_returns: list[float | None] = []
    final_plan_returns: list[float | None] = []
    replayed_window_count = 0
    actionable_window_count = 0
    improved_window_count = 0
    negative_return_hit_count = 0
    negative_return_improved_count = 0
    symbol_eval_count = 0
    missing_plan_window_count = 0
    missing_future_return_window_count = 0
    missing_future_return_dates: list[str] = []
    status_counts: dict[str, int] = {}

    for window_date, payload, history_path in history_rows:
        status = str(payload.get("status") or "unknown")
        status_counts[status] = int(status_counts.get(status) or 0) + 1
        plan_paths = payload.get("plan_paths") if isinstance(payload.get("plan_paths"), dict) else {}
        baseline_path = _resolve_plan_path(repo_root_path, str(plan_paths.get("baseline_plan_path") or ""))
        final_path = _resolve_plan_path(repo_root_path, str(plan_paths.get("final_plan_path") or ""))
        if baseline_path is None:
            missing_plan_window_count += 1
            continue
        baseline_plan = try_read_json(baseline_path)
        final_plan = try_read_json(final_path) if final_path is not None else baseline_plan
        if not isinstance(baseline_plan, dict) or not isinstance(final_plan, dict):
            missing_plan_window_count += 1
            continue
        replayed_window_count += 1
        baseline_signals = _signals_by_symbol(baseline_plan)
        final_signals = _signals_by_symbol(final_plan)
        adjustment = payload.get("distribution_plan_adjustment") if isinstance(payload.get("distribution_plan_adjustment"), dict) else {}
        adjusted_symbols = [str(item) for item in list(adjustment.get("adjusted_symbols") or []) if str(item).strip()]
        if not adjusted_symbols:
            continue

        baseline_plan_total = 0.0
        final_plan_total = 0.0
        window_symbol_rows: list[dict[str, Any]] = []
        for symbol in adjusted_symbols:
            future_ret = _calc_symbol_future_return(
                repo_root=repo_root_path,
                symbol=symbol,
                as_of_date=window_date,
                horizon_days=int(horizon_days),
                entry_delay_days=int(entry_delay_days),
                commission=float(commission),
                slippage=float(slippage),
                day_cache=day_cache,
                available_days=available_days,
            )
            baseline_target = float(_coerce_float((baseline_signals.get(symbol) or {}).get("target_position")) or 0.0)
            final_target = float(_coerce_float((final_signals.get(symbol) or {}).get("target_position")) or 0.0)
            if future_ret is None:
                continue
            baseline_contrib = float(baseline_target * future_ret)
            final_contrib = float(final_target * future_ret)
            delta_contrib = float(final_contrib - baseline_contrib)
            baseline_plan_total += baseline_contrib
            final_plan_total += final_contrib
            symbol_eval_count += 1
            if future_ret < 0.0:
                negative_return_hit_count += 1
                if delta_contrib > 0.0:
                    negative_return_improved_count += 1
            window_symbol_rows.append(
                {
                    "symbol": symbol,
                    "future_return_5d_after_fee": future_ret,
                    "baseline_target_position": baseline_target,
                    "final_target_position": final_target,
                    "baseline_contribution": baseline_contrib,
                    "final_contribution": final_contrib,
                    "delta_contribution": delta_contrib,
                    "improved_vs_baseline": bool(delta_contrib > 0.0),
                }
            )
        if not window_symbol_rows:
            missing_future_return_window_count += 1
            _append_unique(missing_future_return_dates, window_date)
            continue
        actionable_window_count += 1
        window_delta = float(final_plan_total - baseline_plan_total)
        if window_delta > 0.0:
            improved_window_count += 1
        delta_returns.append(window_delta)
        baseline_plan_returns.append(float(baseline_plan_total))
        final_plan_returns.append(float(final_plan_total))
        window_rows.append(
            {
                "as_of_date": window_date,
                "status": str(payload.get("status") or "unknown"),
                "adjusted_symbol_count": int(len(window_symbol_rows)),
                "baseline_plan_return_5d_proxy": float(baseline_plan_total),
                "final_plan_return_5d_proxy": float(final_plan_total),
                "delta_plan_return_5d_proxy": window_delta,
                "improved_vs_baseline": bool(window_delta > 0.0),
                "history_source_path": history_path,
                "baseline_plan_path": baseline_path.as_posix(),
                "final_plan_path": final_path.as_posix() if final_path is not None else "",
                "symbol_rows": window_symbol_rows,
            }
        )

    effective_date = normalize_iso_date(as_of_date) or (
        window_rows[-1]["as_of_date"] if window_rows else (history_rows[-1][0] if history_rows else "")
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if replayed_window_count > 0 else "insufficient_history",
        "as_of_date": effective_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "evaluation_scope": {
            "horizon_days": int(horizon_days),
            "entry_delay_days": int(entry_delay_days),
            "max_windows": int(max_windows),
            "claim_boundary": "baseline_vs_final_candidate_proxy_only",
        },
        "summary": {
            "replayed_window_count": int(replayed_window_count),
            "evaluated_window_count": int(len(window_rows)),
            "actionable_window_count": int(actionable_window_count),
            "improved_window_count": int(improved_window_count),
            "improved_window_rate": (
                float(improved_window_count / len(window_rows)) if window_rows else None
            ),
            "symbol_eval_count": int(symbol_eval_count),
            "missing_plan_window_count": int(missing_plan_window_count),
            "missing_future_return_window_count": int(missing_future_return_window_count),
            "missing_future_return_dates": list(missing_future_return_dates),
            "available_trade_day_end": available_days[-1] if available_days else "",
            "status_counts": dict(status_counts),
            "negative_return_hit_count": int(negative_return_hit_count),
            "negative_return_improved_count": int(negative_return_improved_count),
            "negative_return_improved_rate": (
                float(negative_return_improved_count / negative_return_hit_count)
                if negative_return_hit_count > 0
                else None
            ),
            "baseline_plan_return_5d_proxy_mean": _mean_or_none(baseline_plan_returns),
            "final_plan_return_5d_proxy_mean": _mean_or_none(final_plan_returns),
            "delta_plan_return_5d_proxy_mean": _mean_or_none(delta_returns),
        },
        "window_rows": window_rows,
        "must_not_read_as": [
            "formal_default_switch_authorization",
            "full_portfolio_offline_eval",
            "formal_order_execution_proof",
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
    "DEFAULT_MAX_WINDOWS",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_t_track_long_window_eval",
]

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
DEFAULT_HORIZON_DAY_SET: tuple[int, ...] = (5, 10, 20, 60)
_TRADER_STYLE_HORIZON_CONTRACTS: dict[str, dict[str, Any]] = {
    "stable": {
        "primary_horizon_days": 20,
        "style_horizon_days": [10, 20, 60],
        "human_read": "偏中期利润保留",
    },
    "trend": {
        "primary_horizon_days": 20,
        "style_horizon_days": [10, 20, 60],
        "human_read": "偏趋势延续",
    },
    "opportunistic": {
        "primary_horizon_days": 10,
        "style_horizon_days": [5, 10, 20],
        "human_read": "偏机会窗口兑现",
    },
    "explorer": {
        "primary_horizon_days": 20,
        "style_horizon_days": [10, 20, 60],
        "human_read": "偏修复确认后给时间",
    },
}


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


def _horizon_key(horizon_days: int) -> str:
    return f"{int(horizon_days)}d"


def _normalize_horizon_day_set(primary_horizon_days: int) -> list[int]:
    horizons = {
        int(item)
        for item in (DEFAULT_HORIZON_DAY_SET + (int(primary_horizon_days),))
        if int(item) > 0
    }
    return sorted(horizons)


def _resolve_owner_trader(*, baseline_signal: dict[str, Any], final_signal: dict[str, Any]) -> str:
    for signal in (baseline_signal, final_signal):
        if not isinstance(signal, dict):
            continue
        for key in ("owner_trader", "seat_id"):
            trader = str(signal.get(key) or "").strip()
            if trader:
                return trader
        source_traders = signal.get("source_traders")
        if isinstance(source_traders, list):
            for item in source_traders:
                trader = str(item or "").strip()
                if trader:
                    return trader
    return "unknown"


def _safe_window_horizon_mean(values: dict[int, list[float | None]], *, horizon_days: int) -> float | None:
    return _mean_or_none(values.get(int(horizon_days)) or [])


def _build_trader_style_summary(
    *,
    trader_window_stats: dict[str, dict[str, Any]],
    horizon_days_list: list[int],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for trader, contract in _TRADER_STYLE_HORIZON_CONTRACTS.items():
        stats = trader_window_stats.get(str(trader)) if isinstance(trader_window_stats.get(str(trader)), dict) else {}
        primary_horizon_days = int(contract.get("primary_horizon_days") or 0)
        style_horizon_days = [
            int(item)
            for item in list(contract.get("style_horizon_days") or [])
            if int(item) in horizon_days_list
        ]
        baseline_lists = stats.get("baseline_returns_by_horizon") if isinstance(stats.get("baseline_returns_by_horizon"), dict) else {}
        final_lists = stats.get("final_returns_by_horizon") if isinstance(stats.get("final_returns_by_horizon"), dict) else {}
        delta_lists = stats.get("delta_returns_by_horizon") if isinstance(stats.get("delta_returns_by_horizon"), dict) else {}
        improved_counts = stats.get("improved_counts_by_horizon") if isinstance(stats.get("improved_counts_by_horizon"), dict) else {}
        evaluated_counts = stats.get("evaluated_counts_by_horizon") if isinstance(stats.get("evaluated_counts_by_horizon"), dict) else {}
        by_horizon: dict[str, Any] = {}
        for horizon_days in style_horizon_days:
            horizon_key = _horizon_key(horizon_days)
            baseline_values = baseline_lists.get(horizon_key) if isinstance(baseline_lists.get(horizon_key), list) else []
            final_values = final_lists.get(horizon_key) if isinstance(final_lists.get(horizon_key), list) else []
            delta_values = delta_lists.get(horizon_key) if isinstance(delta_lists.get(horizon_key), list) else []
            evaluated_count = int(evaluated_counts.get(horizon_key) or 0)
            improved_count = int(improved_counts.get(horizon_key) or 0)
            by_horizon[horizon_key] = {
                "evaluated_window_count": evaluated_count,
                "improved_window_count": improved_count,
                "improved_window_rate": (
                    float(improved_count / evaluated_count) if evaluated_count > 0 else None
                ),
                "baseline_plan_return_proxy_mean": _mean_or_none(list(baseline_values)),
                "final_plan_return_proxy_mean": _mean_or_none(list(final_values)),
                "delta_plan_return_proxy_mean": _mean_or_none(list(delta_values)),
            }
        primary_horizon_key = _horizon_key(primary_horizon_days) if primary_horizon_days > 0 else ""
        out[str(trader)] = {
            "primary_horizon_days": primary_horizon_days,
            "style_horizon_days": style_horizon_days,
            "human_read": str(contract.get("human_read") or ""),
            "affected_window_count": int(len(list(stats.get("affected_window_dates") or []))),
            "adjusted_symbol_count": int(stats.get("adjusted_symbol_count") or 0),
            "primary_horizon_key": primary_horizon_key,
            "primary_horizon_read": (
                dict(by_horizon.get(primary_horizon_key) or {}) if primary_horizon_key else {}
            ),
            "by_horizon": by_horizon,
        }
    return out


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
    horizon_days_list = _normalize_horizon_day_set(int(horizon_days))
    history_rows = _load_adjustment_history_rows(
        runtime_root=runtime_root_path,
        as_of_date=as_of_date,
        max_windows=int(max_windows),
    )
    day_cache: dict[str, pd.DataFrame] = {}
    available_days = _list_available_trade_days(repo_root_path)
    future_return_cache: dict[tuple[str, str, int], float | None] = {}
    window_rows: list[dict[str, Any]] = []
    delta_returns: list[float | None] = []
    baseline_plan_returns: list[float | None] = []
    final_plan_returns: list[float | None] = []
    by_horizon_baseline_plan_returns: dict[int, list[float | None]] = {item: [] for item in horizon_days_list}
    by_horizon_final_plan_returns: dict[int, list[float | None]] = {item: [] for item in horizon_days_list}
    by_horizon_delta_returns: dict[int, list[float | None]] = {item: [] for item in horizon_days_list}
    by_horizon_improved_window_count: dict[int, int] = {item: 0 for item in horizon_days_list}
    by_horizon_evaluated_window_count: dict[int, int] = {item: 0 for item in horizon_days_list}
    by_horizon_symbol_eval_count: dict[int, int] = {item: 0 for item in horizon_days_list}
    by_horizon_negative_return_hit_count: dict[int, int] = {item: 0 for item in horizon_days_list}
    by_horizon_negative_return_improved_count: dict[int, int] = {item: 0 for item in horizon_days_list}
    trader_window_stats: dict[str, dict[str, Any]] = {}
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
        baseline_plan_totals_by_horizon = {item: 0.0 for item in horizon_days_list}
        final_plan_totals_by_horizon = {item: 0.0 for item in horizon_days_list}
        window_horizon_symbol_count = {item: 0 for item in horizon_days_list}
        window_horizon_negative_hit_count = {item: 0 for item in horizon_days_list}
        window_horizon_negative_improved_count = {item: 0 for item in horizon_days_list}
        window_trader_totals_by_horizon: dict[str, dict[int, dict[str, float]]] = {}
        window_trader_adjusted_symbols: dict[str, set[str]] = {}
        window_symbol_rows: list[dict[str, Any]] = []
        for symbol in adjusted_symbols:
            baseline_signal = baseline_signals.get(symbol) if isinstance(baseline_signals.get(symbol), dict) else {}
            final_signal = final_signals.get(symbol) if isinstance(final_signals.get(symbol), dict) else {}
            baseline_target = float(_coerce_float((baseline_signal or {}).get("target_position")) or 0.0)
            final_target = float(_coerce_float((final_signal or {}).get("target_position")) or 0.0)
            owner_trader = _resolve_owner_trader(
                baseline_signal=dict(baseline_signal or {}),
                final_signal=dict(final_signal or {}),
            )
            future_return_by_horizon: dict[str, float | None] = {}
            contribution_by_horizon: dict[str, dict[str, Any]] = {}
            has_any_future_return = False
            for horizon_days_item in horizon_days_list:
                cache_key = (window_date, symbol, int(horizon_days_item))
                if cache_key not in future_return_cache:
                    future_return_cache[cache_key] = _calc_symbol_future_return(
                        repo_root=repo_root_path,
                        symbol=symbol,
                        as_of_date=window_date,
                        horizon_days=int(horizon_days_item),
                        entry_delay_days=int(entry_delay_days),
                        commission=float(commission),
                        slippage=float(slippage),
                        day_cache=day_cache,
                        available_days=available_days,
                    )
                future_ret = future_return_cache.get(cache_key)
                horizon_key = _horizon_key(horizon_days_item)
                future_return_by_horizon[horizon_key] = future_ret
                if future_ret is None:
                    contribution_by_horizon[horizon_key] = {
                        "baseline_contribution": None,
                        "final_contribution": None,
                        "delta_contribution": None,
                        "improved_vs_baseline": None,
                    }
                    continue
                has_any_future_return = True
                baseline_contrib = float(baseline_target * future_ret)
                final_contrib = float(final_target * future_ret)
                delta_contrib = float(final_contrib - baseline_contrib)
                contribution_by_horizon[horizon_key] = {
                    "baseline_contribution": baseline_contrib,
                    "final_contribution": final_contrib,
                    "delta_contribution": delta_contrib,
                    "improved_vs_baseline": bool(delta_contrib > 0.0),
                }
                baseline_plan_totals_by_horizon[int(horizon_days_item)] += baseline_contrib
                final_plan_totals_by_horizon[int(horizon_days_item)] += final_contrib
                window_horizon_symbol_count[int(horizon_days_item)] += 1
                by_horizon_symbol_eval_count[int(horizon_days_item)] += 1
                if future_ret < 0.0:
                    window_horizon_negative_hit_count[int(horizon_days_item)] += 1
                    by_horizon_negative_return_hit_count[int(horizon_days_item)] += 1
                    if delta_contrib > 0.0:
                        window_horizon_negative_improved_count[int(horizon_days_item)] += 1
                        by_horizon_negative_return_improved_count[int(horizon_days_item)] += 1
                trader_horizon_stats = window_trader_totals_by_horizon.setdefault(str(owner_trader), {})
                trader_horizon_stats.setdefault(
                    int(horizon_days_item),
                    {"baseline_total": 0.0, "final_total": 0.0},
                )
                trader_horizon_stats[int(horizon_days_item)]["baseline_total"] += baseline_contrib
                trader_horizon_stats[int(horizon_days_item)]["final_total"] += final_contrib
            primary_future_ret = future_return_by_horizon.get(_horizon_key(int(horizon_days)))
            primary_contrib = contribution_by_horizon.get(_horizon_key(int(horizon_days))) if isinstance(contribution_by_horizon.get(_horizon_key(int(horizon_days))), dict) else {}
            if primary_future_ret is not None:
                baseline_plan_total += float(primary_contrib.get("baseline_contribution") or 0.0)
                final_plan_total += float(primary_contrib.get("final_contribution") or 0.0)
                symbol_eval_count += 1
                if float(primary_future_ret) < 0.0:
                    negative_return_hit_count += 1
                    if float(primary_contrib.get("delta_contribution") or 0.0) > 0.0:
                        negative_return_improved_count += 1
            if not has_any_future_return:
                continue
            window_trader_adjusted_symbols.setdefault(str(owner_trader), set()).add(str(symbol))
            window_symbol_rows.append(
                {
                    "symbol": symbol,
                    "owner_trader": owner_trader,
                    "future_return_5d_after_fee": primary_future_ret,
                    "future_return_after_fee_by_horizon": future_return_by_horizon,
                    "baseline_target_position": baseline_target,
                    "final_target_position": final_target,
                    "baseline_contribution": primary_contrib.get("baseline_contribution"),
                    "final_contribution": primary_contrib.get("final_contribution"),
                    "delta_contribution": primary_contrib.get("delta_contribution"),
                    "contribution_by_horizon": contribution_by_horizon,
                    "improved_vs_baseline": primary_contrib.get("improved_vs_baseline"),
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
        horizon_return_rows: dict[str, Any] = {}
        for horizon_days_item in horizon_days_list:
            if int(window_horizon_symbol_count[int(horizon_days_item)]) <= 0:
                continue
            horizon_key = _horizon_key(horizon_days_item)
            baseline_total = float(baseline_plan_totals_by_horizon[int(horizon_days_item)])
            final_total = float(final_plan_totals_by_horizon[int(horizon_days_item)])
            delta_total = float(final_total - baseline_total)
            by_horizon_baseline_plan_returns[int(horizon_days_item)].append(baseline_total)
            by_horizon_final_plan_returns[int(horizon_days_item)].append(final_total)
            by_horizon_delta_returns[int(horizon_days_item)].append(delta_total)
            by_horizon_evaluated_window_count[int(horizon_days_item)] += 1
            if delta_total > 0.0:
                by_horizon_improved_window_count[int(horizon_days_item)] += 1
            horizon_return_rows[horizon_key] = {
                "evaluated_symbol_count": int(window_horizon_symbol_count[int(horizon_days_item)]),
                "baseline_plan_return_proxy": baseline_total,
                "final_plan_return_proxy": final_total,
                "delta_plan_return_proxy": delta_total,
                "improved_vs_baseline": bool(delta_total > 0.0),
                "negative_return_hit_count": int(window_horizon_negative_hit_count[int(horizon_days_item)]),
                "negative_return_improved_count": int(window_horizon_negative_improved_count[int(horizon_days_item)]),
            }
        owner_trader_rows: dict[str, Any] = {}
        for trader, trader_horizon_totals in window_trader_totals_by_horizon.items():
            trader_stats = trader_window_stats.setdefault(
                str(trader),
                {
                    "affected_window_dates": set(),
                    "adjusted_symbol_count": 0,
                    "baseline_returns_by_horizon": {},
                    "final_returns_by_horizon": {},
                    "delta_returns_by_horizon": {},
                    "improved_counts_by_horizon": {},
                    "evaluated_counts_by_horizon": {},
                },
            )
            affected_window_dates = trader_stats.get("affected_window_dates")
            if isinstance(affected_window_dates, set):
                affected_window_dates.add(window_date)
            adjusted_symbol_set = window_trader_adjusted_symbols.get(str(trader)) or set()
            trader_stats["adjusted_symbol_count"] = int(trader_stats.get("adjusted_symbol_count") or 0) + int(len(adjusted_symbol_set))
            horizon_rows_by_trader: dict[str, Any] = {}
            for horizon_days_item, trader_totals in trader_horizon_totals.items():
                horizon_key = _horizon_key(horizon_days_item)
                baseline_total = float(trader_totals.get("baseline_total") or 0.0)
                final_total = float(trader_totals.get("final_total") or 0.0)
                delta_total = float(final_total - baseline_total)
                baseline_rows = trader_stats["baseline_returns_by_horizon"].setdefault(horizon_key, [])
                final_rows = trader_stats["final_returns_by_horizon"].setdefault(horizon_key, [])
                delta_rows = trader_stats["delta_returns_by_horizon"].setdefault(horizon_key, [])
                baseline_rows.append(baseline_total)
                final_rows.append(final_total)
                delta_rows.append(delta_total)
                trader_stats["evaluated_counts_by_horizon"][horizon_key] = int(trader_stats["evaluated_counts_by_horizon"].get(horizon_key) or 0) + 1
                if delta_total > 0.0:
                    trader_stats["improved_counts_by_horizon"][horizon_key] = int(trader_stats["improved_counts_by_horizon"].get(horizon_key) or 0) + 1
                horizon_rows_by_trader[horizon_key] = {
                    "baseline_plan_return_proxy": baseline_total,
                    "final_plan_return_proxy": final_total,
                    "delta_plan_return_proxy": delta_total,
                    "improved_vs_baseline": bool(delta_total > 0.0),
                }
            owner_trader_rows[str(trader)] = {
                "adjusted_symbol_count": int(len(adjusted_symbol_set)),
                "horizon_return_rows": horizon_rows_by_trader,
            }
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
                "horizon_return_rows": horizon_return_rows,
                "owner_trader_rows": owner_trader_rows,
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
            "horizon_day_set": horizon_days_list,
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
            "by_horizon": {
                _horizon_key(horizon_days_item): {
                    "evaluated_window_count": int(by_horizon_evaluated_window_count[int(horizon_days_item)]),
                    "improved_window_count": int(by_horizon_improved_window_count[int(horizon_days_item)]),
                    "improved_window_rate": (
                        float(
                            by_horizon_improved_window_count[int(horizon_days_item)]
                            / by_horizon_evaluated_window_count[int(horizon_days_item)]
                        )
                        if int(by_horizon_evaluated_window_count[int(horizon_days_item)]) > 0
                        else None
                    ),
                    "symbol_eval_count": int(by_horizon_symbol_eval_count[int(horizon_days_item)]),
                    "negative_return_hit_count": int(by_horizon_negative_return_hit_count[int(horizon_days_item)]),
                    "negative_return_improved_count": int(by_horizon_negative_return_improved_count[int(horizon_days_item)]),
                    "negative_return_improved_rate": (
                        float(
                            by_horizon_negative_return_improved_count[int(horizon_days_item)]
                            / by_horizon_negative_return_hit_count[int(horizon_days_item)]
                        )
                        if int(by_horizon_negative_return_hit_count[int(horizon_days_item)]) > 0
                        else None
                    ),
                    "baseline_plan_return_proxy_mean": _safe_window_horizon_mean(
                        by_horizon_baseline_plan_returns,
                        horizon_days=int(horizon_days_item),
                    ),
                    "final_plan_return_proxy_mean": _safe_window_horizon_mean(
                        by_horizon_final_plan_returns,
                        horizon_days=int(horizon_days_item),
                    ),
                    "delta_plan_return_proxy_mean": _safe_window_horizon_mean(
                        by_horizon_delta_returns,
                        horizon_days=int(horizon_days_item),
                    ),
                }
                for horizon_days_item in horizon_days_list
            },
            "by_trader_style": _build_trader_style_summary(
                trader_window_stats={
                    trader: {
                        **dict(stats),
                        "affected_window_dates": sorted(list(stats.get("affected_window_dates") or []))
                        if isinstance(stats.get("affected_window_dates"), set)
                        else list(stats.get("affected_window_dates") or []),
                    }
                    for trader, stats in trader_window_stats.items()
                },
                horizon_days_list=horizon_days_list,
            ),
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

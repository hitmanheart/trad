"""
文件路径：zservices/trading/stock_selection_moe_weekly_compare_service.py
文件名：stock_selection_moe_weekly_compare_service.py
主要功能/职责：
- 生成“监督学习(SL) vs MoE shadow”的周对照报告（自然周；信号层10交易日；组合层周调仓B）。
- 报告只写 SSOT（runtime_data/*.json），不自动切换生产配置；纳入生产必须走人工审核中心确认。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from share.utils.stock_selection_supervised_features import build_forward_return_label, parse_date_ymd
from zinfra.logging import get_logger
from zinfra.utils.offline_mode import enforce_offline_env
from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready
from zservices.preflight.local_data_coverage_service import preflight_local_stock_daily_coverage

logger = get_logger(__name__)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "stock_selection_moe_weekly_compare_last.json"
OUT_HISTORY_DIR = RUNTIME_DIR / "stock_selection_moe_weekly_compare_history"
STOCK_SELECTION_HISTORY_DIR = RUNTIME_DIR / "stock_selection_history"
MOE_SHADOW_HISTORY_DIR = RUNTIME_DIR / "stock_selection_moe_shadow_history"
OUT_REPLAY_LAST = RUNTIME_DIR / "stock_selection_history_replay_last.json"


@dataclass(frozen=True)
class ComparePolicy:
    months: int = 12
    signal_horizon_trading_days: int = 10
    # 组合层：周调仓(B)，并采用 RealDailyBacktestEngine 的 T+1 open 执行语义
    rebalance_mode: str = "weekly"
    deep_backtest_trader_types: tuple[str, ...] = ("stable",)
    initial_capital: float = 100000.0
    commission: float | None = None
    slippage: float | None = None


def _resolve_cost_model_from_policy(pol: ComparePolicy) -> tuple[float, float, str]:
    """Resolve (commission, slippage) with SSOT fallback."""
    if pol.commission is not None and pol.slippage is not None:
        return float(pol.commission), float(pol.slippage), "explicit(compare_policy)"

    from config.unified_config_v2 import get_backtest_config

    bt = get_backtest_config()
    c = float(bt.commission) if pol.commission is None else float(pol.commission)
    s = float(bt.slippage) if pol.slippage is None else float(pol.slippage)
    return c, s, "ssot(config.backtest)"


class _WeeklyRebalanceStrategy:
    """最小策略：只在 week_start_date 收盘生成目标权重，其他交易日不再调仓。"""

    def __init__(self, *, week_start_date: str, target_weights: dict[str, float]) -> None:
        self._week_start_date = str(week_start_date)
        self._target_weights = dict(target_weights)

    def generate_signals(self, timestamp, market_snapshot, market_data):  # noqa: ANN001
        try:
            as_of = timestamp.date().isoformat()
        except Exception:
            return {}
        return dict(self._target_weights) if as_of == self._week_start_date else {}


def generate_stock_selection_moe_weekly_compare_report(
    *,
    policy: ComparePolicy | None = None,
    trader_types: list[str] | None = None,
    write: bool = True,
    recompute: bool = False,
    trace_id: str | None = None,
) -> dict[str, Any]:
    """生成周对照报告（SSOT）。"""
    pol = policy or ComparePolicy()
    commission, slippage, cost_model_source = _resolve_cost_model_from_policy(pol)
    run_trace = str(trace_id or f"moe_weekly_compare:{datetime.now().isoformat()}")

    # --- window ---
    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=int(pol.months * 30.5))
    start_date = start_dt.isoformat()
    end_date = end_dt.isoformat()

    # --- trading calendar & weeks ---
    with enforce_offline_env(reason="moe_weekly_compare_calendar", enabled=True):
        cal = ensure_trading_calendar_ready(
            start_date=start_date,
            end_date=end_date,
            context={"service": "stock_selection_moe_weekly_compare", "trace_id": run_trace},
        )
    if not cal:
        report = {
            "success": False,
            "error": "empty_trading_calendar",
            "generated_at": datetime.now().isoformat(),
            "trace_id": run_trace,
            "window": {"start_date": start_date, "end_date": end_date},
        }
        if write:
            _write_report(report)
        return report

    weeks: dict[tuple[int, int], list[str]] = {}
    for d in cal:
        dt = parse_date_ymd(d)
        if dt is None:
            continue
        iso = dt.date().isocalendar()
        weeks.setdefault((int(iso.year), int(iso.week)), []).append(d)

    # --- selection runner (imports are lazy to avoid UI startup overhead) ---
    if trader_types is None:
        trader_types = ["stable", "trend", "opportunistic"]
    trader_types = [str(x).lower() for x in trader_types if str(x).strip()]
    trader_types = trader_types or ["stable"]

    engine = RealDailyBacktestEngine()

    deep_bt: dict[str, dict[str, Any]] = {}
    signal_weekly: dict[str, dict[str, Any]] = {}
    symbols_seen: set[str] = set()

    for tt in trader_types:
        signal_weekly[tt] = {"sl": [], "moe": []}
        if tt in pol.deep_backtest_trader_types:
            deep_bt[tt] = {"sl": [], "moe": []}

    # capital is tracked per trader_type+mode (only deep_backtest enabled ones)
    capitals: dict[tuple[str, str], float] = {}
    for tt in pol.deep_backtest_trader_types:
        capitals[(tt, "sl")] = float(pol.initial_capital)
        capitals[(tt, "moe")] = float(pol.initial_capital)

    for (iso_year, iso_week), dates in sorted(weeks.items()):
        dates = sorted(dates)
        week_start = dates[0]
        week_end = dates[-1]
        week_key = f"{iso_year}-W{iso_week:02d}"

        for tt in trader_types:
            # 1) selection source:
            # - 默认优先复用 runtime_data/ 的历史落盘事实（更接近生产、且避免隐式下载）。
            # - 可选 recompute=True 才会离线重算（可能耗时/可能触发数据下载，取决于数据源实现）。
            sel_sl = _load_selection_from_history(as_of_date=week_start, trader_type=tt, kind="sl")
            sel_moe = _load_selection_from_history(as_of_date=week_start, trader_type=tt, kind="moe_shadow")
            if recompute:
                # 强制离线：recompute 过程中禁止隐式下载；缺数据将反映为 selection 失败或样本缩减
                with enforce_offline_env(reason="moe_weekly_compare_recompute", enabled=True):
                    if not bool(sel_sl.get("success", False)):
                        sel_sl = _run_selection(
                            as_of_date=week_start,
                            trader_type=tt,
                            mode="sl",
                            trace_id=f"{run_trace}:{week_key}:{tt}:sl",
                        )
                        sel_sl["selection_source"] = "recompute"
                    if not bool(sel_moe.get("success", False)):
                        sel_moe = _run_selection(
                            as_of_date=week_start,
                            trader_type=tt,
                            mode="moe_shadow",
                            trace_id=f"{run_trace}:{week_key}:{tt}:moe",
                        )
                        sel_moe["selection_source"] = "recompute"

            symbols_seen.update([str(x) for x in (sel_sl.get("selected_symbols") or []) if str(x).strip()])
            symbols_seen.update([str(x) for x in (sel_moe.get("selected_symbols") or []) if str(x).strip()])

            # 2) signal quality: 10 trading days forward return (per-stock)
            with enforce_offline_env(reason="moe_weekly_compare_signal_quality", enabled=True):
                sig_sl = _calc_signal_quality(
                    as_of_date=week_start,
                    selected_symbols=sel_sl.get("selected_symbols") or [],
                    horizon_days=int(pol.signal_horizon_trading_days),
                    commission=float(commission),
                    slippage=float(slippage),
                )
                sig_moe = _calc_signal_quality(
                    as_of_date=week_start,
                    selected_symbols=sel_moe.get("selected_symbols") or [],
                    horizon_days=int(pol.signal_horizon_trading_days),
                    commission=float(commission),
                    slippage=float(slippage),
                )
            signal_weekly[tt]["sl"].append({"week": week_key, "as_of_date": week_start, **sig_sl})
            signal_weekly[tt]["moe"].append({"week": week_key, "as_of_date": week_start, **sig_moe})

            # 3) deep backtest: weekly compound using RealDailyBacktestEngine
            if tt not in pol.deep_backtest_trader_types:
                continue

            for mode, sel in (("sl", sel_sl), ("moe", sel_moe)):
                key = (tt, mode)
                symbols = list(sel.get("selected_symbols") or [])
                with enforce_offline_env(reason="moe_weekly_compare_week_data_filter", enabled=True):
                    filt = _filter_symbols_with_full_week_data(
                        symbols=symbols,
                        week_start=week_start,
                        week_end=week_end,
                    )
                if not filt:
                    deep_bt[tt][mode].append(
                        {
                            "week": week_key,
                            "week_start": week_start,
                            "week_end": week_end,
                            "skipped": True,
                            "reason": "no_symbols_with_full_week_data",
                            "input_symbols": int(len(symbols)),
                        }
                    )
                    continue

                w = _equal_weight(filt)
                cap0 = float(capitals.get(key, pol.initial_capital))
                cfg = EvaluationConfig(
                    evaluator_type=EvaluatorType.BACKTEST,
                    evaluation_mode=EvaluationMode.BACKTEST,
                    symbol=str(filt[0]),
                    start_date=str(week_start),
                    end_date=str(week_end),
                    initial_capital=float(cap0),
                    commission=float(commission),
                    slippage=float(slippage),
                    strategy_config={"universe": list(filt)},
                    metadata={"trace_id": run_trace, "week": week_key, "trader_type": tt, "mode": mode},
                )
                strategy = _WeeklyRebalanceStrategy(week_start_date=week_start, target_weights=w)
                try:
                    with enforce_offline_env(reason="moe_weekly_compare_deep_backtest", enabled=True):
                        raw = engine.run_backtest(cfg, strategy_instance=strategy)
                    cap1 = _extract_last_portfolio_value(raw)
                    if cap1 is None or not math.isfinite(cap1) or cap0 <= 0.0:
                        raise ValueError("invalid_portfolio_value")
                    week_ret = (float(cap1) / float(cap0)) - 1.0
                    capitals[key] = float(cap1)
                    deep_bt[tt][mode].append(
                        {
                            "week": week_key,
                            "week_start": week_start,
                            "week_end": week_end,
                            "skipped": False,
                            "universe_size": int(len(filt)),
                            "initial_capital": float(cap0),
                            "final_value": float(cap1),
                            "week_return": float(week_ret),
                            "engine": str(raw.get("engine")),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    deep_bt[tt][mode].append(
                        {
                            "week": week_key,
                            "week_start": week_start,
                            "week_end": week_end,
                            "skipped": True,
                            "reason": "engine_error",
                            "error": str(exc),
                            "universe_size": int(len(filt)),
                        }
                    )

    # --- summarize ---
    summary = _summarize(signal_weekly=signal_weekly, deep_bt=deep_bt, policy=pol)
    preflight = preflight_local_stock_daily_coverage(
        symbols=sorted(symbols_seen),
        start_date=start_date,
        end_date=end_date,
        required_columns=("open", "high", "low", "close", "volume", "amount"),
        sample_limit=200,
    )
    report: dict[str, Any] = {
        "success": True,
        "generated_at": datetime.now().isoformat(),
        "trace_id": run_trace,
        "window": {"start_date": start_date, "end_date": end_date, "months": int(pol.months)},
        "policy": {
            "rebalance_mode": pol.rebalance_mode,
            "signal_horizon_trading_days": int(pol.signal_horizon_trading_days),
            "deep_backtest_trader_types": list(pol.deep_backtest_trader_types),
            "initial_capital": float(pol.initial_capital),
            "commission": float(commission),
            "slippage": float(slippage),
            "cost_model_source": str(cost_model_source),
            "note": "组合层为“周调仓B”的深度验证：按自然周分段运行 RealDailyBacktestEngine 并周复利；"
            "该口径用于对比选股质量趋势，不会自动纳入生产。",
        },
        "selection_source": "history" if not recompute else "history_or_recompute",
        "trader_types": list(trader_types),
        "signal_weekly": signal_weekly,
        "deep_backtest_weekly": deep_bt,
        "summary": summary,
        "recommendation": _recommend(summary),
        "data_preflight": preflight.stats,
    }

    if write:
        _write_report(report)
    return report


def replay_stock_selection_history(
    *,
    window_calendar_days: int = 90,
    trader_types: list[str] | None = None,
    overwrite: bool = False,
    include_moe_shadow: bool = False,
    trace_id: str | None = None,
) -> dict[str, Any]:
    """离线回放：用本地数据补齐 stock_selection_history（以及可选的 moe_shadow_history）。

    目标：为监督学习 baseline / MoE shadow 周对照尽快补齐可回放的历史事实。

    约束：
    - 强制离线（禁止隐式下载）；缺数据会体现在成功率与错误统计中。
    - 不触碰生产配置/开关；仅写入 runtime_data 的 SSOT 快照。
    """
    run_trace = str(trace_id or f"replay_stock_selection:{datetime.now().isoformat()}")
    end_dt = date.today()
    start_dt = end_dt - timedelta(days=int(window_calendar_days))
    start_date = start_dt.isoformat()
    end_date = end_dt.isoformat()

    if trader_types is None:
        trader_types = ["stable", "trend", "opportunistic", "explorer"]
    trader_types = [str(x).lower() for x in list(trader_types) if str(x).strip()]
    trader_types = trader_types or ["stable"]

    cal: list[str] = []
    calendar_error: str | None = None

    def _try_load_calendar_range(s: str, e: str) -> list[str]:
        with enforce_offline_env(reason="stock_selection_history_replay_calendar", enabled=True):
            return ensure_trading_calendar_ready(
                start_date=str(s),
                end_date=str(e),
                context={"service": "stock_selection_history_replay", "trace_id": run_trace},
            )

    try:
        cal = _try_load_calendar_range(start_date, end_date)
    except Exception as exc:  # noqa: BLE001
        calendar_error = str(exc)
        cal = []

    # 若本地日历不覆盖“今天”，则回退到本地日历的最后一个交易日作为 end_date
    # （仍保持离线，不触发隐式下载）。
    if not cal:
        last_local = _try_get_local_calendar_max_date()
        if last_local is not None:
            end_dt2 = last_local
            start_dt2 = end_dt2 - timedelta(days=int(window_calendar_days))
            start_date = start_dt2.isoformat()
            end_date = end_dt2.isoformat()
            try:
                cal = _try_load_calendar_range(start_date, end_date)
                calendar_error = None
            except Exception as exc:  # noqa: BLE001
                calendar_error = str(exc)
                cal = []

    if not cal:
        return {
            "success": False,
            "error": "trading_calendar_empty",
            "generated_at": datetime.now().isoformat(),
            "trace_id": run_trace,
            "calendar_window": {"start_date": start_date, "end_date": end_date},
            "calendar_error": calendar_error,
        }

    return _replay_for_trading_days(
        trading_days=list(cal),
        trader_types=trader_types,
        overwrite=bool(overwrite),
        include_moe_shadow=bool(include_moe_shadow),
        trace_id=run_trace,
        extra_summary={
            "calendar_window": {"start_date": start_date, "end_date": end_date},
            "calendar_error": calendar_error,
        },
    )


def _replay_for_trading_days(
    *,
    trading_days: list[str],
    trader_types: list[str],
    overwrite: bool,
    include_moe_shadow: bool,
    trace_id: str,
    selection_runner: Any | None = None,
    out_sl_dir: Path = STOCK_SELECTION_HISTORY_DIR,
    out_moe_shadow_dir: Path = MOE_SHADOW_HISTORY_DIR,
    summary_last_path: Path | None = OUT_REPLAY_LAST,
    extra_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """可测试的回放实现：给定交易日列表 + runner，写入历史快照并返回统计。"""
    runner = selection_runner or _run_selection

    out_sl_dir.mkdir(parents=True, exist_ok=True)
    if include_moe_shadow:
        out_moe_shadow_dir.mkdir(parents=True, exist_ok=True)

    stats: dict[str, Any] = {
        "success": True,
        "generated_at": datetime.now().isoformat(),
        "trace_id": str(trace_id),
        "trading_days": {"count": int(len(trading_days))},
        "trader_types": list(trader_types),
        "overwrite": bool(overwrite),
        "include_moe_shadow": bool(include_moe_shadow),
        "written": {"sl": 0, "moe_shadow": 0},
        "skipped": {"sl": 0, "moe_shadow": 0},
        "failed_days": 0,
        "errors": [],
    }

    if extra_summary:
        try:
            for k, v in dict(extra_summary).items():
                stats.setdefault(str(k), v)
        except Exception:
            pass

    def _score_records(selected: list[str], scores: list[float]) -> list[dict[str, Any]]:
        if not selected or not scores or len(selected) != len(scores):
            return []
        out: list[dict[str, Any]] = []
        for i, (sym, sc) in enumerate(zip(selected, scores, strict=False), start=1):
            try:
                out.append({"symbol": str(sym), "score": float(sc), "rank": int(i), "metric": "model_score"})
            except Exception:
                continue
        return out

    def _write_snapshot(*, out_dir: Path, as_of_date: str, payload: dict[str, Any]) -> None:
        path = out_dir / f"{as_of_date}_stock_selection_by_trader.json"
        if path.exists() and not overwrite:
            return
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for d in [str(x) for x in trading_days if str(x).strip()]:
        # 只在必要时执行：文件存在且不覆盖 => 直接跳过整天（节省时间）
        sl_path = out_sl_dir / f"{d}_stock_selection_by_trader.json"
        moe_path = out_moe_shadow_dir / f"{d}_stock_selection_by_trader.json"
        if sl_path.exists() and (not overwrite) and (not include_moe_shadow or moe_path.exists()):
            stats["skipped"]["sl"] = int(stats["skipped"]["sl"]) + 1
            if include_moe_shadow:
                stats["skipped"]["moe_shadow"] = int(stats["skipped"]["moe_shadow"]) + 1
            continue

        day_ok = True

        # --- SL snapshot ---
        by_trader_sl: dict[str, Any] = {}
        for tt in trader_types:
            try:
                with enforce_offline_env(reason="stock_selection_history_replay_sl", enabled=True):
                    res = runner(as_of_date=str(d), trader_type=str(tt), mode="sl", trace_id=f"{trace_id}:{d}:{tt}:sl")
            except Exception as exc:  # noqa: BLE001
                day_ok = False
                stats["errors"].append({"as_of_date": d, "trader_type": tt, "mode": "sl", "error": f"runner_exception:{exc!s}"})
                continue

            if not isinstance(res, dict) or not bool(res.get("success", False)):
                day_ok = False
                stats["errors"].append(
                    {
                        "as_of_date": d,
                        "trader_type": tt,
                        "mode": "sl",
                        "error": str((res or {}).get("error") if isinstance(res, dict) else "runner_failed"),
                    }
                )
                continue

            selected = [str(x) for x in (res.get("selected_symbols") or []) if str(x).strip()]
            raw_scores = res.get("scores") or []
            scores = [float(x) for x in raw_scores] if isinstance(raw_scores, list) else []
            row: dict[str, Any] = {
                "trader_type": str(tt),
                "selection_count": int(len(selected)),
                "selected_symbols": selected,
                "scores": _score_records(selected, scores),
                "diagnostics": dict(res.get("diagnostics") or {}) if isinstance(res.get("diagnostics"), dict) else {},
                "used_moe": bool(res.get("used_moe", False)),
                "trace_id": str(res.get("trace_id") or f"{trace_id}:{d}:{tt}"),
            }
            # facts-only 证据：若 runner 提供了“不可交易剔除”统计，则随快照一并落盘（不改变生产语义）。
            if "universe_size_raw" in res:
                try:
                    row["universe_size_raw"] = int(res.get("universe_size_raw") or 0)
                except Exception:
                    pass
            if "universe_excluded_not_tradable" in res:
                try:
                    row["universe_excluded_not_tradable"] = int(res.get("universe_excluded_not_tradable") or 0)
                except Exception:
                    pass
            if "universe_exclusions" in res and isinstance(res.get("universe_exclusions"), dict):
                row["universe_exclusions"] = dict(res.get("universe_exclusions") or {})

            by_trader_sl[str(tt)] = row

        if by_trader_sl:
            sl_payload = {
                "as_of_date": str(d),
                "generated_at": datetime.now().isoformat(),
                "trace_id": str(trace_id),
                "stock_selection_by_trader": by_trader_sl,
                "replay": {"mode": "sl", "trader_types": list(trader_types)},
            }
            # Keep schema compatible with production snapshots:
            # - production: top-level `universe_exclusions` is a facts-only summary (single dict)
            # - replay: per-trader universes differ, so record a facts-only by-trader map under the same key.
            try:
                ue_by_trader: dict[str, Any] = {}
                for tt, row in dict(by_trader_sl).items():
                    if not isinstance(row, dict):
                        continue
                    ue = row.get("universe_exclusions")
                    if isinstance(ue, dict) and ue:
                        ue_by_trader[str(tt)] = dict(ue)
                if ue_by_trader:
                    sl_payload["universe_exclusions"] = {
                        "status": "by_trader",
                        "facts_only": True,
                        "by_trader": ue_by_trader,
                        "source": "zservices.trading.stock_selection_moe_weekly_compare_service",
                    }
            except Exception:
                pass
            if sl_path.exists() and not overwrite:
                stats["skipped"]["sl"] = int(stats["skipped"]["sl"]) + 1
            else:
                _write_snapshot(out_dir=out_sl_dir, as_of_date=str(d), payload=sl_payload)
                stats["written"]["sl"] = int(stats["written"]["sl"]) + 1
        else:
            day_ok = False

        # --- MoE shadow snapshot (optional) ---
        if include_moe_shadow:
            by_trader_moe: dict[str, Any] = {}
            for tt in trader_types:
                try:
                    with enforce_offline_env(reason="stock_selection_history_replay_moe_shadow", enabled=True):
                        res = runner(
                            as_of_date=str(d),
                            trader_type=str(tt),
                            mode="moe_shadow",
                            trace_id=f"{trace_id}:{d}:{tt}:moe_shadow",
                        )
                except Exception as exc:  # noqa: BLE001
                    day_ok = False
                    stats["errors"].append(
                        {"as_of_date": d, "trader_type": tt, "mode": "moe_shadow", "error": f"runner_exception:{exc!s}"}
                    )
                    continue

                if not isinstance(res, dict) or not bool(res.get("success", False)):
                    day_ok = False
                    stats["errors"].append(
                        {
                            "as_of_date": d,
                            "trader_type": tt,
                            "mode": "moe_shadow",
                            "error": str((res or {}).get("error") if isinstance(res, dict) else "runner_failed"),
                        }
                    )
                    continue

                selected = [str(x) for x in (res.get("selected_symbols") or []) if str(x).strip()]
                raw_scores = res.get("scores") or []
                scores = [float(x) for x in raw_scores] if isinstance(raw_scores, list) else []
                row2: dict[str, Any] = {
                    "trader_type": str(tt),
                    "selection_count": int(len(selected)),
                    "selected_symbols": selected,
                    "scores": _score_records(selected, scores),
                    "diagnostics": dict(res.get("diagnostics") or {}) if isinstance(res.get("diagnostics"), dict) else {},
                    "used_moe": bool(res.get("used_moe", False)),
                    "trace_id": str(res.get("trace_id") or f"{trace_id}:{d}:{tt}"),
                }
                if "universe_size_raw" in res:
                    try:
                        row2["universe_size_raw"] = int(res.get("universe_size_raw") or 0)
                    except Exception:
                        pass
                if "universe_excluded_not_tradable" in res:
                    try:
                        row2["universe_excluded_not_tradable"] = int(res.get("universe_excluded_not_tradable") or 0)
                    except Exception:
                        pass
                if "universe_exclusions" in res and isinstance(res.get("universe_exclusions"), dict):
                    row2["universe_exclusions"] = dict(res.get("universe_exclusions") or {})

                by_trader_moe[str(tt)] = row2

            if by_trader_moe:
                moe_payload = {
                    "as_of_date": str(d),
                    "generated_at": datetime.now().isoformat(),
                    "trace_id": str(trace_id),
                    "stock_selection_by_trader": by_trader_moe,
                    "replay": {"mode": "moe_shadow", "trader_types": list(trader_types)},
                }
                try:
                    ue_by_trader2: dict[str, Any] = {}
                    for tt, row in dict(by_trader_moe).items():
                        if not isinstance(row, dict):
                            continue
                        ue = row.get("universe_exclusions")
                        if isinstance(ue, dict) and ue:
                            ue_by_trader2[str(tt)] = dict(ue)
                    if ue_by_trader2:
                        moe_payload["universe_exclusions"] = {
                            "status": "by_trader",
                            "facts_only": True,
                            "by_trader": ue_by_trader2,
                            "source": "zservices.trading.stock_selection_moe_weekly_compare_service",
                        }
                except Exception:
                    pass
                if moe_path.exists() and not overwrite:
                    stats["skipped"]["moe_shadow"] = int(stats["skipped"]["moe_shadow"]) + 1
                else:
                    _write_snapshot(out_dir=out_moe_shadow_dir, as_of_date=str(d), payload=moe_payload)
                    stats["written"]["moe_shadow"] = int(stats["written"]["moe_shadow"]) + 1
            else:
                day_ok = False

        if not day_ok:
            stats["failed_days"] = int(stats["failed_days"]) + 1

    # 只写 last（不做历史目录，避免过度设计）
    if summary_last_path is not None:
        try:
            Path(summary_last_path).parent.mkdir(parents=True, exist_ok=True)
            Path(summary_last_path).write_text(
                json.dumps(stats, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass

    # errors 可能较大：只保留最近 200 条，避免 last 过度膨胀
    try:
        if isinstance(stats.get("errors"), list) and len(stats["errors"]) > 200:
            stats["errors"] = list(stats["errors"])[-200:]
    except Exception:
        pass

    return stats


def _try_get_local_calendar_max_date() -> date | None:
    """从本地统一落盘（trad_data/unified/trading_calendar.csv）推断可用的最大交易日。"""
    try:
        import pandas as pd

        p = Path("trad_data") / "unified" / "trading_calendar.csv"
        if not p.exists():
            return None
        df = pd.read_csv(p, dtype=str)
        if df is None or df.empty:
            return None

        col: str | None = None
        for c in ("trade_date", "date", "cal_date"):
            if c in df.columns:
                col = c
                break
        if col is None:
            return None

        s = df[col].astype(str).str.replace("-", "", regex=False)
        s = s[s.str.len() >= 8]
        if s.empty:
            return None

        mx = max(s.tolist())
        try:
            return datetime.strptime(str(mx)[:8], "%Y%m%d").date()
        except Exception:
            return None
    except Exception:
        return None


def _write_report(report: dict[str, Any]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    OUT_LAST.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    hist = OUT_HISTORY_DIR / f"{ts}_stock_selection_moe_weekly_compare.json"
    hist.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_selection_from_history(*, as_of_date: str, trader_type: str, kind: str) -> dict[str, Any]:
    """从 runtime_data 历史快照读取选股结果。

    kind:
    - "sl": runtime_data/stock_selection_history/{as_of_date}_stock_selection_by_trader.json
    - "moe_shadow": runtime_data/stock_selection_moe_shadow_history/{as_of_date}_stock_selection_by_trader.json
    """
    base = STOCK_SELECTION_HISTORY_DIR if kind == "sl" else MOE_SHADOW_HISTORY_DIR
    path = base / f"{as_of_date}_stock_selection_by_trader.json"
    if not path.exists():
        return {
            "success": False,
            "error": f"missing_snapshot:{path.as_posix()}",
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "mode": "sl" if kind == "sl" else "moe_shadow",
            "selected_symbols": [],
            "selection_source": "history",
        }
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "success": False,
            "error": f"read_snapshot_failed:{exc}",
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "mode": "sl" if kind == "sl" else "moe_shadow",
            "selected_symbols": [],
            "selection_source": "history",
        }
    payload = raw if isinstance(raw, dict) else {}
    by_trader = payload.get("stock_selection_by_trader")
    if not isinstance(by_trader, dict):
        return {
            "success": False,
            "error": "invalid_snapshot:no_stock_selection_by_trader",
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "mode": "sl" if kind == "sl" else "moe_shadow",
            "selected_symbols": [],
            "selection_source": "history",
        }
    tt = str(trader_type).lower()
    rec = by_trader.get(tt) or by_trader.get(str(trader_type))
    if not isinstance(rec, dict):
        return {
            "success": False,
            "error": f"snapshot_missing_trader:{tt}",
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "mode": "sl" if kind == "sl" else "moe_shadow",
            "selected_symbols": [],
            "selection_source": "history",
        }
    selected = rec.get("selected_symbols") or rec.get("selections") or []
    scores = rec.get("scores") or []
    diagnostics = rec.get("diagnostics") or {}
    return {
        "success": True,
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "mode": "sl" if kind == "sl" else "moe_shadow",
        "selected_symbols": [str(x) for x in list(selected or []) if str(x).strip()],
        "scores": list(scores) if isinstance(scores, list) else [],
        "diagnostics": dict(diagnostics) if isinstance(diagnostics, dict) else {},
        "used_moe": bool(rec.get("used_moe", False)),
        "selection_source": "history",
        "snapshot_path": str(path.as_posix()),
    }


def _run_selection(*, as_of_date: str, trader_type: str, mode: str, trace_id: str) -> dict[str, Any]:
    """跑一次“选股输出”（只返回可回放摘要；不落盘、不改生产）。"""
    try:
        from share.contracts.symbol_service_contracts import SymbolServiceConfig, SymbolSource
        from strategies.stock_selector_moe import create_stock_selector
        from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
        from zservices.data.unified_symbol_service import UnifiedSymbolService
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            coerce_market_snapshot_df,
            filter_universe_tradable_as_of_snapshot,
            run_stock_selection,
        )
    except Exception as exc:  # pragma: no cover
        return {"success": False, "error": f"import_error:{exc}", "selected_symbols": []}

    # SSOT universe
    symbol_service = UnifiedSymbolService()
    if hasattr(symbol_service, "is_initialized") and not symbol_service.is_initialized:
        symbol_service.initialize()

    cfg = SymbolServiceConfig(
        source=SymbolSource.STOCK_POOL_MANAGER,
        filter_st_stocks=True,
        config_manager=None,
    )
    res = symbol_service.get_stock_symbols(cfg)
    universe = list(res.symbols or [])

    if not universe:
        return {"success": False, "error": "empty_universe", "selected_symbols": []}

    # 候选预收敛：优先复用 CandidateGeneration（更贴近生产链路），失败则回退到截断 SSOT。
    candidate_universe: list[str] = []
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
        from trad_data.stock_pool_factory import StockPoolManagerFactory
        from zservices.trading.candidate_generation_service import generate_candidates_by_trader

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        stock_pool = spm.get_stock_pool()

        req_cg = CandidateGenerationRequest(
            as_of_date=str(as_of_date),
            universe_symbols=list(universe),
            trader_types=[str(trader_type)],
            max_candidates_by_trader={str(trader_type): 200},
            market_env=None,
            trace_id=str(trace_id),
        )
        cg_res = generate_candidates_by_trader(req_cg, stock_pool=stock_pool, config={})
        by_tt = cg_res.candidate_symbols_by_trader if cg_res is not None else None
        if isinstance(by_tt, dict):
            cand = by_tt.get(str(trader_type)) or by_tt.get(str(trader_type).lower())
            if isinstance(cand, list):
                candidate_universe = [str(x) for x in cand if str(x).strip()]
    except Exception:
        candidate_universe = []

    if not candidate_universe:
        # 回退：固定上限，避免全市场加载
        candidate_universe = universe[:200]

    dm_factory = get_unified_data_manager_factory()
    data_manager = dm_factory.get_instance(source="local")
    try:
        market_data = data_manager.load_equity_market_data(as_of_date=str(as_of_date), universe=list(candidate_universe))
    except Exception as exc:
        return {"success": False, "error": f"load_market_data_failed:{exc}", "selected_symbols": []}

    # 上移：recompute 模式也对齐生产链路，在生成选股快照之前先剔除“停牌/不可交易/数据陈旧”的标的。
    # 注意：这里只基于已加载的本地行情快照做 facts-only 判断，不触发任何下载。
    raw_universe_size = int(len(candidate_universe))
    universe_exclusions: dict[str, Any] | None = None
    try:
        snap = coerce_market_snapshot_df(market_data)
        kept, excl_diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
            market_snapshot=snap,
        )
        candidate_universe = list(kept)
        universe_exclusions = dict(excl_diag)
    except Exception as exc:  # pragma: no cover - best effort; must not block recompute
        universe_exclusions = {
            "status": "error",
            "as_of_date": str(as_of_date),
            "reason": f"tradability_filter_error:{exc}",
            "facts_only": True,
            "source": "zservices.trading.stock_selection_moe_weekly_compare_service",
        }

    base_cfg: dict[str, Any] = {}
    if mode == "sl":
        base_cfg = {"use_moe": False, "supervised_enabled": True}
    elif mode == "moe_shadow":
        base_cfg = {"use_moe": True, "moe_rollout_percentage": 100.0, "supervised_enabled": False}
    else:
        return {"success": False, "error": f"unknown_mode:{mode}", "selected_symbols": []}

    selector = create_stock_selector(base_cfg, data_manager=data_manager)
    req = build_stock_selection_request(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_universe),
        trace_id=str(trace_id),
    )
    try:
        res2 = run_stock_selection(selector, req, market_data)
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": f"run_stock_selection_failed:{exc}", "selected_symbols": []}

    return {
        "success": True,
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "mode": str(mode),
        "universe_size_raw": int(raw_universe_size),
        "universe_excluded_not_tradable": int(max(0, raw_universe_size - len(candidate_universe))),
        "universe_exclusions": dict(universe_exclusions or {}),
        "selected_symbols": list(res2.selected_symbols or []),
        "scores": list(res2.scores or []),
        "used_moe": bool(res2.used_moe),
        "diagnostics": dict(res2.diagnostics or {}),
    }


def _calc_signal_quality(
    *,
    as_of_date: str,
    selected_symbols: list[str],
    horizon_days: int,
    commission: float,
    slippage: float,
) -> dict[str, Any]:
    from zinfra.persistence.unified_data_manager import get_unified_data_manager

    mgr = get_unified_data_manager()
    labeled: list[float] = []
    dropped = 0
    for sym in list(selected_symbols or []):
        try:
            base_dt = parse_date_ymd(as_of_date)
            if base_dt is None:
                dropped += 1
                continue
            end = (base_dt + timedelta(days=int(horizon_days) + 30)).isoformat()
            df = mgr.get_stock_data(symbol=str(sym), start_date=str(as_of_date), end_date=end)
            y = build_forward_return_label(
                ohlcv_df=df,
                as_of_date=str(as_of_date),
                horizon_days=int(horizon_days),
                commission=float(commission),
                slippage=float(slippage),
            )
            if y is None or (not math.isfinite(float(y))):
                dropped += 1
                continue
            labeled.append(float(y))
        except Exception:
            dropped += 1

    hit = sum(1 for v in labeled if v > 0.0)
    avg = float(sum(labeled) / len(labeled)) if labeled else 0.0
    return {
        "selected_count": int(len(selected_symbols or [])),
        "labeled_count": int(len(labeled)),
        "dropped_count": int(dropped),
        "avg_forward_return": float(avg),
        "hit_rate": float(hit / len(labeled)) if labeled else 0.0,
    }


def _filter_symbols_with_full_week_data(*, symbols: list[str], week_start: str, week_end: str) -> list[str]:
    """过滤出在该周内满足 OHLCV 覆盖与交易日对齐的标的（避免引擎 fail-fast）。"""
    from zinfra.persistence.unified_data_manager import get_unified_data_manager

    cal = ensure_trading_calendar_ready(start_date=str(week_start), end_date=str(week_end), context={"kind": "week"})
    cal_set = set(cal)
    if not cal_set:
        return []

    mgr = get_unified_data_manager()
    ok: list[str] = []
    for sym in list(symbols or []):
        try:
            df = mgr.get_stock_data(symbol=str(sym), start_date=str(week_start), end_date=str(week_end))
            if df is None or getattr(df, "empty", True):
                continue
            # normalize date index
            try:
                if "date" in df.columns:
                    df = df.copy()
                    df["date"] = df["date"].astype(str)
            except Exception:
                pass
            try:
                if not hasattr(df, "index"):
                    continue
                idx = df.index
                # If not a DatetimeIndex, try coerce.
                import pandas as pd  # local import to keep service light

                if not isinstance(idx, pd.DatetimeIndex):
                    if "date" in df.columns:
                        df = df.copy()
                        df["date"] = pd.to_datetime(df["date"], errors="coerce")
                        df = df.dropna(subset=["date"]).set_index("date")
                    elif "trade_date" in df.columns:
                        df = df.copy()
                        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
                        df = df.dropna(subset=["trade_date"]).set_index("trade_date")
                    else:
                        continue
                df.index = pd.to_datetime(df.index, errors="coerce").normalize()
                df = df[~df.index.isna()]
            except Exception:
                continue

            required = {"open", "high", "low", "close"}
            if not required.issubset(set(df.columns)):
                continue

            available = {d.strftime("%Y-%m-%d") for d in df.index.to_list()}
            if not cal_set.issubset(available):
                continue
            ok.append(str(sym))
        except Exception:
            continue

    return ok


def _equal_weight(symbols: list[str]) -> dict[str, float]:
    syms = [str(s) for s in symbols if str(s).strip()]
    if not syms:
        return {}
    w = 1.0 / float(len(syms))
    return {s: float(w) for s in syms}


def _extract_last_portfolio_value(raw: dict[str, Any]) -> float | None:
    hist = raw.get("portfolio_history")
    if not isinstance(hist, list) or not hist:
        return None
    last = hist[-1]
    if not isinstance(last, dict):
        return None
    try:
        return float(last.get("portfolio_value"))
    except Exception:
        return None


def _summarize(*, signal_weekly: dict[str, Any], deep_bt: dict[str, Any], policy: ComparePolicy) -> dict[str, Any]:
    out: dict[str, Any] = {"trader": {}}

    for tt, payload in (signal_weekly or {}).items():
        t: dict[str, Any] = {}
        for mode in ("sl", "moe"):
            key = mode if mode == "sl" else "moe"
            # signal_weekly uses keys sl/moe
            series = payload.get("sl" if mode == "sl" else "moe")
            if not isinstance(series, list) or not series:
                t[f"signal_{key}"] = {"weeks": 0}
                continue
            vals = [float(x.get("avg_forward_return", 0.0) or 0.0) for x in series if isinstance(x, dict)]
            hits = [float(x.get("hit_rate", 0.0) or 0.0) for x in series if isinstance(x, dict)]
            t[f"signal_{key}"] = {
                "weeks": int(len(series)),
                "avg_forward_return_mean": float(sum(vals) / len(vals)) if vals else 0.0,
                "hit_rate_mean": float(sum(hits) / len(hits)) if hits else 0.0,
            }

        # deep backtest summary (only enabled for subset)
        bt = deep_bt.get(tt) if isinstance(deep_bt, dict) else None
        if isinstance(bt, dict):
            for mode in ("sl", "moe"):
                recs = bt.get(mode)
                if not isinstance(recs, list) or not recs:
                    t[f"deep_{mode}"] = {"weeks": 0}
                    continue
                ok = [r for r in recs if isinstance(r, dict) and not bool(r.get("skipped", False))]
                rets = [float(r.get("week_return", 0.0) or 0.0) for r in ok]
                total = 1.0
                for r in rets:
                    total *= (1.0 + float(r))
                t[f"deep_{mode}"] = {
                    "weeks": int(len(ok)),
                    "weekly_return_mean": float(sum(rets) / len(rets)) if rets else 0.0,
                    "total_return_compound": float(total - 1.0),
                    "note": "周分段复利(周调仓B)；用于对比趋势，不自动纳入生产。",
                }

        out["trader"][tt] = t

    out["policy"] = {
        "months": int(policy.months),
        "signal_horizon_trading_days": int(policy.signal_horizon_trading_days),
        "deep_backtest_trader_types": list(policy.deep_backtest_trader_types),
    }
    return out


def _recommend(summary: dict[str, Any]) -> dict[str, Any]:
    """给出“是否建议申请纳入生产”的提示（只提示，不自动切换）。"""
    # 默认：保持 shadow
    rec: dict[str, Any] = {"decision": "keep_shadow", "reason": "insufficient_evidence"}

    trader = (summary or {}).get("trader")
    if not isinstance(trader, dict):
        return rec

    # 以 stable 的深度回测为主裁决（默认 deep_backtest_trader_types=("stable",)）
    st = trader.get("stable")
    if not isinstance(st, dict):
        return rec

    moe = st.get("deep_moe")
    sl = st.get("deep_sl")
    if not isinstance(moe, dict) or not isinstance(sl, dict):
        return rec

    if int(moe.get("weeks", 0) or 0) < 4 or int(sl.get("weeks", 0) or 0) < 4:
        return rec

    try:
        moe_ret = float(moe.get("total_return_compound", 0.0) or 0.0)
        sl_ret = float(sl.get("total_return_compound", 0.0) or 0.0)
    except Exception:
        return rec

    # 简单门槛：MoE 在同口径下不劣于 SL，且差值达到一个小缓冲（避免噪声误判）
    if moe_ret >= sl_ret + 0.01:
        return {
            "decision": "propose_promote",
            "reason": "moe_outperforms_sl_on_deep_backtest",
            "evidence": {"stable_total_return_compound": {"sl": sl_ret, "moe": moe_ret}},
        }

    # 显著落后：建议考虑废弃/降级（仍需人工确认）
    if moe_ret <= sl_ret - 0.03:
        return {
            "decision": "propose_deprecate",
            "reason": "moe_underperforms_sl_on_deep_backtest",
            "evidence": {"stable_total_return_compound": {"sl": sl_ret, "moe": moe_ret}},
        }

    return rec

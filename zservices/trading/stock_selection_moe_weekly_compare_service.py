"""
文件路径：zservices/trading/stock_selection_moe_weekly_compare_service.py
文件名：stock_selection_moe_weekly_compare_service.py
主要功能/职责：
- 生成“监督学习(SL) vs MoE shadow”的周对照报告（自然周；信号层=可执行 open->open(H=5, T+1 entry)；组合层周调仓B）。
- 报告只写 SSOT（runtime_data/*.json），不自动切换生产配置；纳入生产必须走人工审核中心确认。
- 自 `2026-03-27` 起，本服务仅保留为研究/临时工具；不再作为 LGBM 正式自动晋级主门禁。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from share.utils.stock_selection_moe_weekly_compare_service_helpers import (
    calc_equal_weight_turnover as _helper_calc_equal_weight_turnover,
    equal_weight as _helper_equal_weight,
    extract_engine_facts as _helper_extract_engine_facts,
    extract_engine_name as _helper_extract_engine_name,
    extract_last_portfolio_value as _helper_extract_last_portfolio_value,
    pick_random_topk as _helper_pick_random_topk,
    safe_float as _helper_safe_float,
    stable_int_seed as _helper_stable_int_seed,
    summarize_order_rejections as _helper_summarize_order_rejections,
    topk_ssot_stage1 as _helper_topk_ssot_stage1,
)
from share.utils.stock_selection_supervised_features import build_open_to_open_return_label, parse_date_ymd
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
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
COMPARE_FAIRNESS_MAX_STALE_DAYS = 14
DEEP_BACKTEST_MIN_BARS = 3
DEEP_BACKTEST_WARMUP_CALENDAR_DAYS = 14


def _run_backtest_via_unified(
    ue: UnifiedTrainingEvaluator,
    *,
    config: EvaluationConfig,
    strategy_instance: Any,
) -> Any:
    """Run backtest via UnifiedTrainingEvaluator (single evaluation entrypoint).

    Notes:
    - This service is a *facts-only evidence report*. It must not introduce a second backtest entrypoint.
    - UnifiedTrainingEvaluator(BACKTEST) routes to BacktestEngine -> RealDailyBacktestEngine (T+1 open),
      keeping execution semantics unchanged while unifying the external call surface.
    """
    req = EvaluationRequest(config=config, strategy_instance=strategy_instance)
    resp = ue.evaluate(req)
    if not hasattr(resp, "is_success") or not callable(getattr(resp, "is_success")):
        raise TypeError("UnifiedTrainingEvaluator must return EvaluationResponse for EvaluationRequest input")
    if not resp.is_success():
        raise ValueError(getattr(resp.result, "error_message", "") or "unified_backtest_failed")
    return resp.result


def _safe_float(value: Any) -> float | None:
    return _helper_safe_float(value)


def _stable_int_seed(parts: list[str]) -> int:
    return _helper_stable_int_seed(parts)


def _pick_random_topk(*, symbols: list[str], k: int, seed: int) -> list[str]:
    return _helper_pick_random_topk(symbols=symbols, k=k, seed=seed)


def _topk_ssot_stage1(*, trader_type: str) -> int:
    return _helper_topk_ssot_stage1(trader_type=trader_type)


@dataclass(frozen=True)
class ComparePolicy:
    months: int = 12
    # 说明：12m 长窗当前只用于研究/临时证据，不再作为正式自动晋级主门禁。
    # 信号层：与阶段一 SSOT 对齐（K1）：T 日出信号，T+1 开盘进场，持有 H=5 个交易日后开盘出场
    signal_entry_delay_days: int = 1
    signal_horizon_trading_days: int = 5
    # B1: per-trader horizon（标签/评估口径对齐持仓语义；未配置则回退到 signal_horizon_trading_days）
    per_trader_horizon: dict[str, int] = field(
        default_factory=lambda: {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 5}
    )
    # 组合层：周调仓(B)，并采用 RealDailyBacktestEngine 的 T+1 open 执行语义
    rebalance_mode: str = "weekly"
    deep_backtest_trader_types: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
    initial_capital: float = 100000.0
    commission: float | None = None
    slippage: float | None = None
    # 性能/取样：当窗口很长（24/30 个月）时，逐周重算会非常慢。
    # 允许做“按周步进”采样（例如 stride=4 表示每 4 周取 1 周），用于快速给出方向性证据。
    # 默认 1 = 不采样（逐周）。
    week_stride: int = 1
    # 低复杂度“降换手”实验（仅对比/不进 production）：LGBM sticky TopK
    # 语义：每周 TopK 中，先保留上周 TopK 的前 keep_ratio 部分（保持集合更稳定），再用本周 TopK 补齐。
    # - keep_ratio=0 表示关闭实验
    # - 该实验必须标记 excluded_from_comparison，不参与 recommendation（避免阶段一口径被污染）
    lgbm_sticky_keep_ratio: float = 0.7
    # 是否为 sticky 实验额外跑 deep backtest（会显著增加耗时；默认关闭）
    # 仍默认关闭：避免在未明确开启对比回测时产生大量耗时（可手动开启验证）。
    lgbm_sticky_enable_deep_backtest: bool = False
    # Baseline experiments (用于回答“模型是否真的比随便选更赚钱”；不进入 recommendation)
    baseline_random_enabled: bool = False
    baseline_amount_enabled: bool = False
    # baseline_random 运行批次数：用于避免单次随机抽样“刚好特别好/特别差”的偶然性。
    # 注意：该基线仅用于证据对照，不进入 recommendation。
    baseline_random_runs: int = 1
    # baseline 是否跑 deep backtest（会增加耗时；默认关闭）
    baseline_enable_deep_backtest: bool = False


@dataclass
class _SelectionRunnerContext:
    """Cache heavy init objects for a single report run.

    24/30 个月窗口会触发大量 _run_selection 调用；如果每次都初始化 StockPool/UnifiedDataManager，
    会非常慢且日志爆炸。该 ctx 只在本次 report 生命周期内复用（不做全局单例，避免测试互相污染）。
    """

    universe: list[str]
    data_manager: Any
    stock_pool: Any | None
    selector_cache: dict[str, Any]


def _build_runner_context(*, trace_id: str) -> _SelectionRunnerContext:
    """Best-effort build cached context for selection runs (facts-only; offline-safe)."""
    from share.contracts.symbol_service_contracts import SymbolServiceConfig, SymbolSource
    from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
    from zservices.data.unified_symbol_service import UnifiedSymbolService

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
    universe = [str(x) for x in list(res.symbols or []) if str(x).strip()]

    # Data manager (local-only)
    dm_factory = get_unified_data_manager_factory()
    data_manager = dm_factory.get_instance(source="local")

    # Stock pool for candidate generation (best-effort)
    stock_pool = None
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        stock_pool = spm.get_stock_pool()
    except Exception as exc:  # pragma: no cover
        logger.warning(f"StockPool 初始化失败，将回退到 universe 截断: {exc} [trace_id={trace_id}]")

    return _SelectionRunnerContext(
        universe=universe,
        data_manager=data_manager,
        stock_pool=stock_pool,
        selector_cache={},
    )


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


def _resolve_deep_backtest_start_date(*, trading_calendar: list[str], week_start: str, min_bars: int) -> str:
    days = [str(x) for x in (trading_calendar or []) if str(x).strip()]
    if not days:
        return str(week_start)
    try:
        idx = days.index(str(week_start))
    except ValueError:
        return str(week_start)
    need = max(0, int(min_bars) - 1)
    start_idx = max(0, idx - need)
    return str(days[start_idx])


def generate_stock_selection_moe_weekly_compare_report(
    *,
    policy: ComparePolicy | None = None,
    trader_types: list[str] | None = None,
    end_date: str | None = None,
    lgbm_manifest_path: str | None = None,
    write: bool = True,
    recompute: bool = False,
    trace_id: str | None = None,
) -> dict[str, Any]:
    """生成周对照报告（SSOT）。"""
    pol = policy or ComparePolicy()
    commission, slippage, cost_model_source = _resolve_cost_model_from_policy(pol)
    run_trace = str(trace_id or f"moe_weekly_compare:{datetime.now().isoformat()}")
    runner_ctx = _build_runner_context(trace_id=run_trace)

    # --- window (SSOT, stage-1 semantics) ---
    # label = open(t+entry_delay) -> open(t+entry_delay+horizon)
    # So we must keep enough forward data for the last weeks; otherwise signal_quality drops to 0.
    requested_end_dt = None
    if end_date:
        try:
            dt0 = parse_date_ymd(str(end_date))
            requested_end_dt = dt0.date() if dt0 is not None else None
        except Exception:
            requested_end_dt = None
    if requested_end_dt is None:
        requested_end_dt = datetime.now().date()

    # B1: end_date 对齐必须使用“最大 horizon”，否则 stable(H=20) 会大面积 labeled_count=0。
    try:
        max_h = int(max([int(x) for x in (pol.per_trader_horizon or {}).values()] or [int(pol.signal_horizon_trading_days)]))
    except Exception:
        max_h = int(pol.signal_horizon_trading_days)
    lookahead_td = int(pol.signal_entry_delay_days) + int(max_h)
    end_dt, end_date_diag = _resolve_effective_end_date(
        requested_end_dt=requested_end_dt,
        lookahead_trading_days=int(lookahead_td),
    )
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
    deep_bt_calendar_start = (start_dt - timedelta(days=int(DEEP_BACKTEST_WARMUP_CALENDAR_DAYS))).isoformat()
    with enforce_offline_env(reason="moe_weekly_compare_calendar_deep_bt", enabled=True):
        cal_for_deep_bt = ensure_trading_calendar_ready(
            start_date=deep_bt_calendar_start,
            end_date=end_date,
            context={"service": "stock_selection_moe_weekly_compare_deep_bt", "trace_id": run_trace},
        )
    if not cal:
        report = {
            "success": False,
            "error": "empty_trading_calendar",
            "generated_at": datetime.now().isoformat(),
            "trace_id": run_trace,
            "window": {"start_date": start_date, "end_date": end_date, "end_date_diag": end_date_diag},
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

    ue = UnifiedTrainingEvaluator()

    deep_bt: dict[str, dict[str, Any]] = {}
    signal_weekly: dict[str, dict[str, Any]] = {}
    symbols_seen: set[str] = set()
    # Stage-1: MoE remains shadow only; excluded from comparison-based recommendation.
    mode_policy = {
        "sl": {"status": "included"},
        "lgbm": {"status": "included"},
        "moe_shadow": {"status": "excluded_from_comparison", "reason": "stage1_excluded"},
    }
    lgbm_manifest = _load_lgbm_ranker_manifest(manifest_path=lgbm_manifest_path)
    lgbm_selector_override = _build_lgbm_selector_override_from_manifest(lgbm_manifest)
    prev_selected: dict[tuple[str, str], list[str]] = {}
    # Turnover is computed at "weekly rebalance" level (equal-weight approximation).
    # Keep a per-week map so deep backtest rows can carry the same turnover evidence.
    turnover_by_week: dict[tuple[str, str, str], dict[str, Any]] = {}
    # Experiments (must not affect stage-1 recommendation)
    sticky_enabled = bool(getattr(pol, "lgbm_sticky_keep_ratio", 0.0) and float(pol.lgbm_sticky_keep_ratio) > 0.0)
    sticky_deep_enabled = bool(sticky_enabled and bool(getattr(pol, "lgbm_sticky_enable_deep_backtest", False)))
    signal_weekly_sticky: dict[str, dict[str, Any]] = {}
    deep_bt_sticky: dict[str, dict[str, Any]] = {}
    capitals_sticky: dict[tuple[str, str], float] = {}
    baseline_random_enabled = bool(getattr(pol, "baseline_random_enabled", False))
    baseline_amount_enabled = bool(getattr(pol, "baseline_amount_enabled", False))
    baseline_enabled = bool(baseline_random_enabled or baseline_amount_enabled)
    baseline_deep_enabled = bool(baseline_enabled and bool(getattr(pol, "baseline_enable_deep_backtest", False)))
    baseline_random_runs = int(max(1, int(getattr(pol, "baseline_random_runs", 1) or 1))) if baseline_random_enabled else 0
    baseline_random_modes = [f"baseline_random_r{i}" for i in range(int(baseline_random_runs or 0))]
    # Low-turnover random baseline: apply sticky TopK to the raw random selection.
    # This is the *fair* baseline when comparing against low-turnover trader types (e.g. stable).
    baseline_random_sticky_modes = [f"baseline_random_sticky_r{i}" for i in range(int(baseline_random_runs or 0))] if baseline_random_enabled else []
    baseline_signal_weekly: dict[str, dict[str, list[dict[str, Any]]]] = {}
    baseline_deep_weekly: dict[str, dict[str, list[dict[str, Any]]]] = {}
    capitals_baseline: dict[tuple[str, str], float] = {}
    # C2: extra baselines (evidence only; excluded from recommendation)
    baseline_equal_weight_weekly: dict[str, list[dict[str, Any]]] = {}
    baseline_csi300_weekly: list[dict[str, Any]] = []
    baseline_primary_trader = "stable" if "stable" in set(trader_types or []) else (trader_types[0] if trader_types else "stable")

    # Best-effort load CSI300 index daily (facts-only; missing => skip baseline).
    csi300_df = None
    try:
        from config.path_manager import PathManager

        pm = PathManager()
        raw_root = Path(pm.get_data_dir("raw"))
        csi300_path = raw_root / "index" / "daily" / "000300.SH_daily.csv"
        if csi300_path.exists():
            csi300_df = pd.read_csv(csi300_path, usecols=["date", "open"])
            if csi300_df is not None and not csi300_df.empty:
                csi300_df = csi300_df.copy()
                csi300_df["date"] = csi300_df["date"].astype(str)
                csi300_df["open"] = pd.to_numeric(csi300_df["open"], errors="coerce").astype(float)
                csi300_df = csi300_df.dropna(subset=["date", "open"])
    except Exception:
        csi300_df = None

    for tt in trader_types:
        signal_weekly[tt] = {"sl": [], "lgbm": [], "moe": []}
        if tt in pol.deep_backtest_trader_types:
            deep_bt[tt] = {"sl": [], "lgbm": [], "moe": []}
        if sticky_enabled:
            # Keep the same shape so we can reuse _summarize().
            signal_weekly_sticky[tt] = {"sl": [], "lgbm": [], "moe": []}
            if sticky_deep_enabled and tt in pol.deep_backtest_trader_types:
                deep_bt_sticky[tt] = {"sl": [], "lgbm": [], "moe": []}
        if baseline_enabled:
            # Baselines are stored under experiments; keep separate lists per baseline kind.
            pass

    # capital is tracked per trader_type+mode (only deep_backtest enabled ones)
    capitals: dict[tuple[str, str], float] = {}
    for tt in pol.deep_backtest_trader_types:
        capitals[(tt, "sl")] = float(pol.initial_capital)
        capitals[(tt, "lgbm")] = float(pol.initial_capital)
        capitals[(tt, "moe")] = float(pol.initial_capital)
        if sticky_deep_enabled:
            capitals_sticky[(tt, "lgbm")] = float(pol.initial_capital)
        if baseline_deep_enabled:
            if baseline_random_enabled:
                for bmode in baseline_random_modes:
                    capitals_baseline[(tt, str(bmode))] = float(pol.initial_capital)
            if baseline_amount_enabled:
                capitals_baseline[(tt, "baseline_amount")] = float(pol.initial_capital)

    week_items = list(sorted(weeks.items()))
    stride = int(max(1, int(getattr(pol, "week_stride", 1) or 1)))
    for idx, ((iso_year, iso_week), dates) in enumerate(week_items):
        if stride > 1 and (idx % stride) != 0:
            continue
        dates = sorted(dates)
        week_start = dates[0]
        week_end = dates[-1]
        week_key = f"{iso_year}-W{iso_week:02d}"

        for tt in trader_types:
            # 1) selection source:
            # - 默认优先复用 runtime_data/ 的历史落盘事实（更接近生产、且避免隐式下载）。
            # - 可选 recompute=True 才会离线重算（可能耗时/可能触发数据下载，取决于数据源实现）。
            sel_sl = _load_selection_from_history(as_of_date=week_start, trader_type=tt, kind="sl")
            # LGBMRanker 当前不从生产快照回放：只在对比服务里按需离线重算（避免扩大生产快照内容）。
            sel_lgbm = {"success": False, "error": "no_history(lgbm)", "selected_symbols": []}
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
                            runner_ctx=runner_ctx,
                        )
                        sel_sl["selection_source"] = "recompute"
                    # LGBMRanker: always recompute (no history path)
                        sel_lgbm = _run_selection(
                            as_of_date=week_start,
                            trader_type=tt,
                            mode="lgbm_ranker",
                            trace_id=f"{run_trace}:{week_key}:{tt}:lgbm",
                            runner_ctx=runner_ctx,
                            selector_config_override=lgbm_selector_override,
                        )
                    sel_lgbm["selection_source"] = "recompute"
                    # Stage-1 policy (P0-4): MoE shadow is excluded from comparison and recommendation.
                    # To keep this report tractable and avoid accidental heavy compute/logging, we do NOT
                    # recompute MoE when history is missing; we only best-effort load its snapshots.
            else:
                # Non-recompute mode still runs LGBMRanker on-demand (offline) so report includes it.
                with enforce_offline_env(reason="moe_weekly_compare_lgbm_on_demand", enabled=True):
                    sel_lgbm = _run_selection(
                        as_of_date=week_start,
                        trader_type=tt,
                        mode="lgbm_ranker",
                        trace_id=f"{run_trace}:{week_key}:{tt}:lgbm",
                        runner_ctx=runner_ctx,
                        selector_config_override=lgbm_selector_override,
                    )
                    sel_lgbm["selection_source"] = "on_demand"

            symbols_seen.update([str(x) for x in (sel_sl.get("selected_symbols") or []) if str(x).strip()])
            symbols_seen.update([str(x) for x in (sel_lgbm.get("selected_symbols") or []) if str(x).strip()])
            symbols_seen.update([str(x) for x in (sel_moe.get("selected_symbols") or []) if str(x).strip()])

            # 1.5) experiment: LGBM sticky TopK (降换手；不污染阶段一 recommendation)
            sel_lgbm_sticky: dict[str, Any] | None = None
            sticky_diag: dict[str, Any] | None = None
            if sticky_enabled:
                curr_topk = list(sel_lgbm.get("selected_symbols") or [])
                prev_topk = prev_selected.get((tt, "lgbm_sticky"))
                sticky_syms, sticky_diag = _apply_sticky_topk(
                    prev=prev_topk,
                    curr=curr_topk,
                    keep_ratio=float(getattr(pol, "lgbm_sticky_keep_ratio", 0.0) or 0.0),
                )
                sel_lgbm_sticky = {"success": True, "selected_symbols": list(sticky_syms)}
                symbols_seen.update([str(x) for x in (sticky_syms or []) if str(x).strip()])

            # 2) signal quality (SSOT): executable open->open(T+1 entry) with per-trader horizon (B1)
            try:
                horizon_td = int((pol.per_trader_horizon or {}).get(str(tt).lower(), int(pol.signal_horizon_trading_days)))
            except Exception:
                horizon_td = int(pol.signal_horizon_trading_days)
            with enforce_offline_env(reason="moe_weekly_compare_signal_quality", enabled=True):
                sig_sl = _calc_signal_quality(
                    as_of_date=week_start,
                    selected_symbols=sel_sl.get("selected_symbols") or [],
                    entry_delay_days=int(pol.signal_entry_delay_days),
                    horizon_days=int(horizon_td),
                    commission=float(commission),
                    slippage=float(slippage),
                )
                sig_lgbm = _calc_signal_quality(
                    as_of_date=week_start,
                    selected_symbols=sel_lgbm.get("selected_symbols") or [],
                    entry_delay_days=int(pol.signal_entry_delay_days),
                    horizon_days=int(horizon_td),
                    commission=float(commission),
                    slippage=float(slippage),
                )
                sig_moe = _calc_signal_quality(
                    as_of_date=week_start,
                    selected_symbols=sel_moe.get("selected_symbols") or [],
                    entry_delay_days=int(pol.signal_entry_delay_days),
                    horizon_days=int(horizon_td),
                    commission=float(commission),
                    slippage=float(slippage),
                )
                sig_lgbm_sticky = None
                if sel_lgbm_sticky is not None:
                    sig_lgbm_sticky = _calc_signal_quality(
                        as_of_date=week_start,
                        selected_symbols=sel_lgbm_sticky.get("selected_symbols") or [],
                        entry_delay_days=int(pol.signal_entry_delay_days),
                        horizon_days=int(horizon_td),
                        commission=float(commission),
                        slippage=float(slippage),
                    )
            # turnover (weekly rebalance semantics; equal-weight approximation)
            t_sl = _calc_equal_weight_turnover(prev=prev_selected.get((tt, "sl")), curr=sel_sl.get("selected_symbols"))
            t_lgbm = _calc_equal_weight_turnover(prev=prev_selected.get((tt, "lgbm")), curr=sel_lgbm.get("selected_symbols"))
            t_moe = _calc_equal_weight_turnover(prev=prev_selected.get((tt, "moe")), curr=sel_moe.get("selected_symbols"))
            t_lgbm_sticky = None
            if sel_lgbm_sticky is not None:
                t_lgbm_sticky = _calc_equal_weight_turnover(
                    prev=prev_selected.get((tt, "lgbm_sticky")),
                    curr=sel_lgbm_sticky.get("selected_symbols"),
                )
            # Persist turnover evidence for reuse in deep backtest rows (facts-only).
            turnover_by_week[(str(tt), "sl", str(week_key))] = dict(t_sl or {})
            turnover_by_week[(str(tt), "lgbm", str(week_key))] = dict(t_lgbm or {})
            turnover_by_week[(str(tt), "moe", str(week_key))] = dict(t_moe or {})
            if isinstance(t_lgbm_sticky, dict):
                turnover_by_week[(str(tt), "lgbm_sticky", str(week_key))] = dict(t_lgbm_sticky or {})
            prev_selected[(tt, "sl")] = list(sel_sl.get("selected_symbols") or [])
            prev_selected[(tt, "lgbm")] = list(sel_lgbm.get("selected_symbols") or [])
            prev_selected[(tt, "moe")] = list(sel_moe.get("selected_symbols") or [])
            if sel_lgbm_sticky is not None:
                prev_selected[(tt, "lgbm_sticky")] = list(sel_lgbm_sticky.get("selected_symbols") or [])

            signal_weekly[tt]["sl"].append(
                {
                    "week": week_key,
                    "as_of_date": week_start,
                    **sig_sl,
                    "turnover": t_sl,
                    "selection_diagnostics": dict(sel_sl.get("diagnostics") or {}),
                }
            )
            signal_weekly[tt]["lgbm"].append(
                {
                    "week": week_key,
                    "as_of_date": week_start,
                    **sig_lgbm,
                    "turnover": t_lgbm,
                    "selection_diagnostics": dict(sel_lgbm.get("diagnostics") or {}),
                }
            )
            signal_weekly[tt]["moe"].append(
                {
                    "week": week_key,
                    "as_of_date": week_start,
                    **sig_moe,
                    "turnover": t_moe,
                    "selection_diagnostics": dict(sel_moe.get("diagnostics") or {}),
                }
            )
            if sel_lgbm_sticky is not None and isinstance(sig_lgbm_sticky, dict) and isinstance(t_lgbm_sticky, dict):
                signal_weekly_sticky[tt]["lgbm"].append(
                    {
                        "week": week_key,
                        "as_of_date": week_start,
                        **sig_lgbm_sticky,
                        "turnover": t_lgbm_sticky,
                        "sticky": dict(sticky_diag or {}),
                    }
                )

            # C2 baselines (evidence-only; excluded from recommendation)
            # 等权候选池应按 trader 全覆盖，后续超额收益才能统一看，不再只剩 primary_trader 有基线。
            cand = []
            try:
                cand = list(sel_lgbm.get("candidate_universe_tradable") or [])
            except Exception:
                cand = []
            if not cand:
                try:
                    cand = list(sel_sl.get("candidate_universe_tradable") or [])
                except Exception:
                    cand = []
            if cand:
                sig_eq = _calc_signal_quality(
                    as_of_date=week_start,
                    selected_symbols=[str(x) for x in cand],
                    entry_delay_days=int(pol.signal_entry_delay_days),
                    horizon_days=int(horizon_td),
                    commission=float(commission),
                    slippage=float(slippage),
                )
                baseline_equal_weight_weekly.setdefault(str(tt), []).append(
                    {
                        "week": week_key,
                        "as_of_date": week_start,
                        "baseline": {"kind": "equal_weight_candidate_pool", "candidate_count": int(len(cand))},
                        **(sig_eq or {}),
                    }
                )

            if str(tt) == str(baseline_primary_trader):
                # CSI300 baseline (open-to-open, aligned with signal horizon)
                if csi300_df is not None and hasattr(csi300_df, "empty") and not bool(csi300_df.empty):
                    try:
                        dates = list(csi300_df["date"].astype(str).tolist())
                        pos = int(dates.index(str(week_start)))
                        entry = pos + int(pol.signal_entry_delay_days)
                        exit_ = pos + int(pol.signal_entry_delay_days) + int(horizon_td)
                        if 0 <= entry < len(dates) and 0 <= exit_ < len(dates):
                            open_entry = float(csi300_df["open"].iloc[entry])
                            open_exit = float(csi300_df["open"].iloc[exit_])
                            if open_entry > 0.0:
                                y = float(open_exit / open_entry - 1.0) - 2.0 * float(commission + slippage)
                                baseline_csi300_weekly.append(
                                    {
                                        "week": week_key,
                                        "as_of_date": week_start,
                                        "baseline": {"kind": "csi300_open_open", "symbol": "000300.SH"},
                                        "avg_forward_return": float(y),
                                    }
                                )
                    except Exception:
                        pass

            # 2.5) baselines (random / liquidity-amount): evidence only, excluded from recommendation
            if baseline_enabled:
                if baseline_random_enabled:
                    # Important: baseline_random must NOT call _run_selection (too heavy; also re-loads snapshots).
                    # We reuse the already computed tradability-filtered candidate pool from SL/LGBM selection.
                    cand = []
                    try:
                        cand = list(sel_lgbm.get("candidate_universe_tradable") or [])
                    except Exception:
                        cand = []
                    if not cand:
                        try:
                            cand = list(sel_sl.get("candidate_universe_tradable") or [])
                        except Exception:
                            cand = []
                    if not cand:
                        cand = list((runner_ctx.universe or [])[:200])

                    topk = max(1, int(_topk_ssot_stage1(trader_type=str(tt))))
                    k = int(min(int(topk), int(len(cand))))
                    # Multiple runs to reduce single-sample randomness.
                    for run_idx, bmode in enumerate(list(baseline_random_modes or ["baseline_random_r0"])):
                        seed = _stable_int_seed([str(run_trace), str(week_key), str(tt), "baseline_random", str(run_idx)])
                        picked = _pick_random_topk(symbols=[str(x) for x in cand], k=k, seed=int(seed)) if k > 0 else []
                        symbols_seen.update([str(x) for x in picked if str(x).strip()])

                        # --- raw random baseline (high turnover; evidence only) ---
                        sig_b = _calc_signal_quality(
                            as_of_date=week_start,
                            selected_symbols=list(picked),
                            entry_delay_days=int(pol.signal_entry_delay_days),
                            horizon_days=int(horizon_td),
                            commission=float(commission),
                            slippage=float(slippage),
                        )
                        t_b = _calc_equal_weight_turnover(
                            prev=prev_selected.get((tt, str(bmode))),
                            curr=list(picked),
                        )
                        prev_selected[(tt, str(bmode))] = list(picked)
                        turnover_by_week[(str(tt), str(bmode), str(week_key))] = dict(t_b or {})
                        baseline_signal_weekly.setdefault(str(bmode), {}).setdefault(tt, []).append(
                            {
                                "week": week_key,
                                "as_of_date": week_start,
                                "baseline": {"kind": "random", "run_index": int(run_idx), "seed": int(seed), "k": int(k), "candidate_count": int(len(cand))},
                                **sig_b,
                                "turnover": t_b,
                            }
                        )

                        # --- sticky random baseline (low turnover; fair baseline for stable) ---
                        bmode_sticky = None
                        try:
                            bmode_sticky = baseline_random_sticky_modes[int(run_idx)] if baseline_random_sticky_modes else None
                        except Exception:
                            bmode_sticky = None
                        if bmode_sticky:
                            cap = _turnover_soft_cap(trader_type=str(tt))
                            # For equal-size TopK, turnover ~= 1 - overlap_ratio, so keep_ratio >= 1 - cap
                            # is a simple way to hit the soft cap (best-effort; overlap may be higher by chance).
                            keep_ratio = 0.0
                            if cap is not None:
                                try:
                                    # Safety margin: discrete TopK + random fill may slightly exceed the target cap.
                                    keep_ratio = float(max(0.0, min(0.95, (1.0 - float(cap)) + 0.05)))
                                except Exception:
                                    keep_ratio = 0.0
                            sticky_syms, sticky_diag = _apply_sticky_topk(
                                prev=prev_selected.get((tt, str(bmode_sticky))),
                                curr=list(picked),
                                keep_ratio=float(keep_ratio),
                            )
                            sig_s = _calc_signal_quality(
                                as_of_date=week_start,
                                selected_symbols=list(sticky_syms),
                                entry_delay_days=int(pol.signal_entry_delay_days),
                                horizon_days=int(horizon_td),
                                commission=float(commission),
                                slippage=float(slippage),
                            )
                            t_s = _calc_equal_weight_turnover(
                                prev=prev_selected.get((tt, str(bmode_sticky))),
                                curr=list(sticky_syms),
                            )
                            prev_selected[(tt, str(bmode_sticky))] = list(sticky_syms)
                            turnover_by_week[(str(tt), str(bmode_sticky), str(week_key))] = dict(t_s or {})
                            baseline_signal_weekly.setdefault(str(bmode_sticky), {}).setdefault(tt, []).append(
                                {
                                    "week": week_key,
                                    "as_of_date": week_start,
                                    "baseline": {
                                        "kind": "random_sticky",
                                        "source": "baseline_random",
                                        "run_index": int(run_idx),
                                        "seed": int(seed),
                                        "k": int(k),
                                        "candidate_count": int(len(cand)),
                                        "keep_ratio": float(keep_ratio),
                                        "sticky": dict(sticky_diag or {}),
                                        "soft_cap": float(cap) if cap is not None else None,
                                    },
                                    **sig_s,
                                    "turnover": t_s,
                                }
                            )

                if baseline_amount_enabled:
                    with enforce_offline_env(reason="moe_weekly_compare_baseline_amount", enabled=True):
                        sel_b = _run_selection(
                            as_of_date=week_start,
                            trader_type=tt,
                            mode="baseline_amount",
                            trace_id=f"{run_trace}:{week_key}:{tt}:baseline_amount",
                            runner_ctx=runner_ctx,
                        )
                    sig_b = _calc_signal_quality(
                        as_of_date=week_start,
                        selected_symbols=sel_b.get("selected_symbols") or [],
                        entry_delay_days=int(pol.signal_entry_delay_days),
                        horizon_days=int(horizon_td),
                        commission=float(commission),
                        slippage=float(slippage),
                    )
                    t_b = _calc_equal_weight_turnover(
                        prev=prev_selected.get((tt, "baseline_amount")),
                        curr=sel_b.get("selected_symbols"),
                    )
                    prev_selected[(tt, "baseline_amount")] = list(sel_b.get("selected_symbols") or [])
                    turnover_by_week[(str(tt), "baseline_amount", str(week_key))] = dict(t_b or {})
                    baseline_signal_weekly.setdefault("baseline_amount", {}).setdefault(tt, []).append(
                        {"week": week_key, "as_of_date": week_start, **sig_b, "turnover": t_b}
                    )

            # 3) deep backtest: weekly compound using RealDailyBacktestEngine
            if tt not in pol.deep_backtest_trader_types:
                continue

            for mode, sel in (("sl", sel_sl), ("lgbm", sel_lgbm), ("moe", sel_moe)):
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
                deep_bt_start = _resolve_deep_backtest_start_date(
                    trading_calendar=cal_for_deep_bt,
                    week_start=week_start,
                    min_bars=int(DEEP_BACKTEST_MIN_BARS),
                )
                cfg = EvaluationConfig(
                    evaluator_type=EvaluatorType.BACKTEST,
                    evaluation_mode=EvaluationMode.BACKTEST,
                    symbol=str(filt[0]),
                    start_date=str(deep_bt_start),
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
                        raw = _run_backtest_via_unified(ue, config=cfg, strategy_instance=strategy)
                    cap1 = _extract_last_portfolio_value(raw)
                    if cap1 is None or not math.isfinite(cap1) or cap0 <= 0.0:
                        raise ValueError("invalid_portfolio_value")
                    week_ret = (float(cap1) / float(cap0)) - 1.0
                    ord_rej = _summarize_order_rejections(raw)
                    capitals[key] = float(cap1)
                    deep_bt[tt][mode].append(
                        {
                            "week": week_key,
                            "week_start": week_start,
                            "week_end": week_end,
                            "backtest_start": str(deep_bt_start),
                            "skipped": False,
                            "universe_size": int(len(filt)),
                            "initial_capital": float(cap0),
                            "final_value": float(cap1),
                            "week_return": float(week_ret),
                            "engine": _extract_engine_name(raw),
                            "order_rejection": ord_rej,
                            "turnover": turnover_by_week.get((str(tt), str(mode), str(week_key))),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    deep_bt[tt][mode].append(
                        {
                            "week": week_key,
                            "week_start": week_start,
                            "week_end": week_end,
                            "backtest_start": str(deep_bt_start),
                            "skipped": True,
                            "reason": "engine_error",
                            "error": str(exc),
                            "universe_size": int(len(filt)),
                        }
                    )

            # experiment deep: sticky TopK（仅用于研究对照，不进入 recommendation）
            if sticky_deep_enabled and sel_lgbm_sticky is not None and tt in deep_bt_sticky:
                mode = "lgbm"
                key = (tt, "lgbm")
                symbols = list(sel_lgbm_sticky.get("selected_symbols") or [])
                with enforce_offline_env(reason="moe_weekly_compare_week_data_filter_sticky", enabled=True):
                    filt = _filter_symbols_with_full_week_data(symbols=symbols, week_start=week_start, week_end=week_end)
                if not filt:
                    deep_bt_sticky[tt][mode].append(
                        {
                            "week": week_key,
                            "week_start": week_start,
                            "week_end": week_end,
                            "skipped": True,
                            "reason": "no_symbols_with_full_week_data",
                            "input_symbols": int(len(symbols)),
                        }
                    )
                else:
                    w = _equal_weight(filt)
                    cap0 = float(capitals_sticky.get(key, pol.initial_capital))
                    deep_bt_start = _resolve_deep_backtest_start_date(
                        trading_calendar=cal_for_deep_bt,
                        week_start=week_start,
                        min_bars=int(DEEP_BACKTEST_MIN_BARS),
                    )
                    cfg = EvaluationConfig(
                        evaluator_type=EvaluatorType.BACKTEST,
                        evaluation_mode=EvaluationMode.BACKTEST,
                        symbol=str(filt[0]),
                        start_date=str(deep_bt_start),
                        end_date=str(week_end),
                        initial_capital=float(cap0),
                        commission=float(commission),
                        slippage=float(slippage),
                        strategy_config={"universe": list(filt)},
                        metadata={"trace_id": run_trace, "week": week_key, "trader_type": tt, "mode": "lgbm_sticky"},
                    )
                    strategy = _WeeklyRebalanceStrategy(week_start_date=week_start, target_weights=w)
                    try:
                        with enforce_offline_env(reason="moe_weekly_compare_deep_backtest_sticky", enabled=True):
                            raw = _run_backtest_via_unified(ue, config=cfg, strategy_instance=strategy)
                        cap1 = _extract_last_portfolio_value(raw)
                        if cap1 is None or not math.isfinite(cap1) or cap0 <= 0.0:
                            raise ValueError("invalid_portfolio_value")
                        week_ret = (float(cap1) / float(cap0)) - 1.0
                        ord_rej = _summarize_order_rejections(raw)
                        capitals_sticky[key] = float(cap1)
                        deep_bt_sticky[tt][mode].append(
                            {
                                "week": week_key,
                                "week_start": week_start,
                                "week_end": week_end,
                                "backtest_start": str(deep_bt_start),
                                "skipped": False,
                                "universe_size": int(len(filt)),
                                "initial_capital": float(cap0),
                                "final_value": float(cap1),
                                "week_return": float(week_ret),
                                "engine": _extract_engine_name(raw),
                                "order_rejection": ord_rej,
                                "turnover": turnover_by_week.get((str(tt), "lgbm_sticky", str(week_key))),
                            }
                        )
                    except Exception as exc:  # noqa: BLE001
                        deep_bt_sticky[tt][mode].append(
                            {
                                "week": week_key,
                                "week_start": week_start,
                                "week_end": week_end,
                                "backtest_start": str(deep_bt_start),
                                "skipped": True,
                                "reason": "engine_error",
                                "error": str(exc),
                                "universe_size": int(len(filt)),
                            }
                        )

            # baseline deep backtest (optional; evidence only)
            if baseline_deep_enabled:
                bmodes: list[str] = []
                if baseline_random_enabled:
                    bmodes.extend(list(baseline_random_modes or ["baseline_random_r0"]))
                    bmodes.extend(list(baseline_random_sticky_modes or []))
                if baseline_amount_enabled:
                    bmodes.append("baseline_amount")
                for bmode in bmodes:
                    # Reuse last baseline selection for this week from prev_selected (already updated above).
                    symbols = list(prev_selected.get((tt, bmode)) or [])
                    if not symbols:
                        baseline_deep_weekly.setdefault(bmode, {}).setdefault(tt, []).append(
                            {
                                "week": week_key,
                                "week_start": week_start,
                                "week_end": week_end,
                                "skipped": True,
                                "reason": "empty_selection",
                                "input_symbols": 0,
                            }
                        )
                        continue
                    with enforce_offline_env(reason=f"moe_weekly_compare_week_data_filter_{bmode}", enabled=True):
                        filt = _filter_symbols_with_full_week_data(symbols=symbols, week_start=week_start, week_end=week_end)
                    if not filt:
                        baseline_deep_weekly.setdefault(bmode, {}).setdefault(tt, []).append(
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
                    cap0 = float(capitals_baseline.get((tt, bmode), pol.initial_capital))
                    deep_bt_start = _resolve_deep_backtest_start_date(
                        trading_calendar=cal_for_deep_bt,
                        week_start=week_start,
                        min_bars=int(DEEP_BACKTEST_MIN_BARS),
                    )
                    cfg = EvaluationConfig(
                        evaluator_type=EvaluatorType.BACKTEST,
                        evaluation_mode=EvaluationMode.BACKTEST,
                        symbol=str(filt[0]),
                        start_date=str(deep_bt_start),
                        end_date=str(week_end),
                        initial_capital=float(cap0),
                        commission=float(commission),
                        slippage=float(slippage),
                        strategy_config={"universe": list(filt)},
                        metadata={"trace_id": run_trace, "week": week_key, "trader_type": tt, "mode": bmode},
                    )
                    strategy = _WeeklyRebalanceStrategy(week_start_date=week_start, target_weights=w)
                    try:
                        with enforce_offline_env(reason=f"moe_weekly_compare_deep_backtest_{bmode}", enabled=True):
                            raw = _run_backtest_via_unified(ue, config=cfg, strategy_instance=strategy)
                        cap1 = _extract_last_portfolio_value(raw)
                        if cap1 is None or not math.isfinite(cap1) or cap0 <= 0.0:
                            raise ValueError("invalid_portfolio_value")
                        week_ret = (float(cap1) / float(cap0)) - 1.0
                        ord_rej = _summarize_order_rejections(raw)
                        capitals_baseline[(tt, bmode)] = float(cap1)
                        baseline_deep_weekly.setdefault(bmode, {}).setdefault(tt, []).append(
                            {
                                "week": week_key,
                                "week_start": week_start,
                                "week_end": week_end,
                                "backtest_start": str(deep_bt_start),
                                "skipped": False,
                                "universe_size": int(len(filt)),
                                "initial_capital": float(cap0),
                                "final_value": float(cap1),
                                "week_return": float(week_ret),
                                "engine": _extract_engine_name(raw),
                                "order_rejection": ord_rej,
                                "turnover": turnover_by_week.get((str(tt), str(bmode), str(week_key))),
                            }
                        )
                    except Exception as exc:  # noqa: BLE001
                        baseline_deep_weekly.setdefault(bmode, {}).setdefault(tt, []).append(
                            {
                                "week": week_key,
                                "week_start": week_start,
                                "week_end": week_end,
                                "backtest_start": str(deep_bt_start),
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
    experiments: dict[str, Any] = {}
    if sticky_enabled:
        experiments["lgbm_sticky_topk"] = {
            "status": "excluded_from_comparison",
            "reason": "turnover_control_experiment",
            "policy": {
                "keep_ratio": float(getattr(pol, "lgbm_sticky_keep_ratio", 0.0) or 0.0),
                "enable_deep_backtest": bool(sticky_deep_enabled),
                "note": "先稳再快：用集合粘性压换手；仅用于对比实验，不进入阶段一 recommendation。",
            },
            "mode_policy": {"lgbm_sticky_topk": {"status": "excluded_from_comparison", "reason": "experiment"}},
            "signal_weekly": signal_weekly_sticky,
            "deep_backtest_weekly": deep_bt_sticky,
            "summary": _summarize(signal_weekly=signal_weekly_sticky, deep_bt=deep_bt_sticky, policy=pol),
        }
    if baseline_enabled:
        if baseline_random_enabled:
            runs_total = int(len(list(baseline_random_modes or ["baseline_random_r0"])))
            for bmode in list(baseline_random_modes or ["baseline_random_r0"]):
                exp_sig = baseline_signal_weekly.get(str(bmode), {})
                exp_deep = baseline_deep_weekly.get(str(bmode)) if baseline_deep_enabled else None
                suffix = str(bmode).split("_")[-1]  # e.g. "r0"
                exp_name = f"baseline_random_topk_{suffix}"
                experiments[exp_name] = {
                    "status": "excluded_from_comparison",
                    "reason": "baseline_random_topk",
                    "policy": {
                        "note": "从候选池随机选 TopK（raw，高换手；用于上限对照，不适合直接与低换手 trader 做可落地比较）",
                        "runs_total": int(runs_total),
                        "run_mode": str(bmode),
                        "deep_enabled": bool(baseline_deep_enabled),
                    },
                    "mode_policy": {exp_name: {"status": "excluded_from_comparison", "reason": "baseline"}},
                    "signal_weekly": exp_sig,
                    "deep_backtest_weekly": exp_deep or {},
                    "summary": _summarize_experiment(signal_weekly=exp_sig, deep_weekly=exp_deep, policy=pol),
                }

            # Fair baseline: sticky random constrained by turnover soft cap (best-effort)
            for bmode in list(baseline_random_sticky_modes or []):
                exp_sig = baseline_signal_weekly.get(str(bmode), {})
                exp_deep = baseline_deep_weekly.get(str(bmode)) if baseline_deep_enabled else None
                suffix = str(bmode).split("_")[-1]  # e.g. "r0"
                exp_name = f"baseline_random_sticky_topk_{suffix}"
                experiments[exp_name] = {
                    "status": "excluded_from_comparison",
                    "reason": "baseline_random_sticky_topk",
                    "policy": {
                        "note": "从候选池随机选 TopK 后应用 sticky（低换手、公平基线；用于回答“在可落地换手约束下是否仍强于模型”）",
                        "runs_total": int(runs_total),
                        "run_mode": str(bmode),
                        "deep_enabled": bool(baseline_deep_enabled),
                        "keep_ratio_source": "derived_from_turnover_soft_cap(keep_ratio=1-cap)",
                    },
                    "mode_policy": {exp_name: {"status": "excluded_from_comparison", "reason": "baseline"}},
                    "signal_weekly": exp_sig,
                    "deep_backtest_weekly": exp_deep or {},
                    "summary": _summarize_experiment(signal_weekly=exp_sig, deep_weekly=exp_deep, policy=pol),
                }
        if baseline_amount_enabled:
            exp_sig = baseline_signal_weekly.get("baseline_amount", {})
            exp_deep = baseline_deep_weekly.get("baseline_amount") if baseline_deep_enabled else None
            experiments["baseline_amount_topk"] = {
                "status": "excluded_from_comparison",
                "reason": "baseline_amount_topk",
                "policy": {"note": "按当日成交额 amount 排序选 TopK；用于对照", "deep_enabled": bool(baseline_deep_enabled)},
                "mode_policy": {"baseline_amount_topk": {"status": "excluded_from_comparison", "reason": "baseline"}},
                "signal_weekly": exp_sig,
                "deep_backtest_weekly": exp_deep or {},
                "summary": _summarize_experiment(signal_weekly=exp_sig, deep_weekly=exp_deep, policy=pol),
            }

        # C2: equal-weight candidate pool baseline (primary trader only; evidence-only)
        if baseline_equal_weight_weekly:
            experiments["baseline_equal_weight_candidate_pool"] = {
                "status": "excluded_from_comparison",
                "reason": "baseline_equal_weight_candidate_pool",
                "policy": {"note": "候选池等权（可交易性过滤后）；用于回答“是否存在超额收益”", "primary_trader": str(baseline_primary_trader)},
                "mode_policy": {"baseline_equal_weight_candidate_pool": {"status": "excluded_from_comparison", "reason": "baseline"}},
                "signal_weekly": dict(baseline_equal_weight_weekly),
                "deep_backtest_weekly": {},
                "summary": _summarize_experiment(signal_weekly=dict(baseline_equal_weight_weekly), deep_weekly=None, policy=pol),
            }

        # C2: CSI300 baseline (open-to-open aligned with signal horizon; evidence-only)
        if baseline_csi300_weekly:
            vals = []
            for r in list(baseline_csi300_weekly):
                try:
                    vals.append(float(r.get("avg_forward_return")))
                except Exception:
                    pass
            experiments["baseline_csi300"] = {
                "status": "excluded_from_comparison",
                "reason": "baseline_index_csi300",
                "policy": {"note": "沪深300 指数（open->open）作为市场基准；用于判断是否有超额收益", "symbol": "000300.SH"},
                "mode_policy": {"baseline_csi300": {"status": "excluded_from_comparison", "reason": "baseline"}},
                "signal_weekly": {"index": list(baseline_csi300_weekly)},
                "deep_backtest_weekly": {},
                "summary": {"weeks_evaluated": int(len(vals)), "mean_forward_return": float(sum(vals) / max(1, len(vals)))} if vals else {},
            }
    _attach_equal_weight_excess_metrics(summary=summary, experiments=experiments)
    latest_training_entry = _try_load_latest_moe_training_entry()
    label_version_by_trader: dict[str, str] = {}
    label_family_by_trader: dict[str, str] = {}
    horizon_days_by_trader: dict[str, int] = {}
    try:
        for m in list((lgbm_manifest or {}).get("models") or []):
            if not isinstance(m, dict):
                continue
            tt = str(m.get("trader_type") or "").lower().strip()
            if not tt:
                continue
            lv = str(m.get("label_version") or "").strip()
            if lv:
                label_version_by_trader[tt] = lv
            lf = str(m.get("label_family") or "").strip()
            if lf:
                label_family_by_trader[tt] = lf
            try:
                horizon_days_by_trader[tt] = int(m.get("horizon_days"))
            except Exception:
                pass
    except Exception:
        label_version_by_trader = {}
        label_family_by_trader = {}
        horizon_days_by_trader = {}
    compare_scope_by_trader = _build_compare_scope_by_trader(summary, min_weeks=10)
    compare_fairness_gate = _build_compare_fairness_gate(
        lgbm_manifest=lgbm_manifest,
        latest_training_entry=latest_training_entry,
        compare_end_date=end_date,
    )
    report: dict[str, Any] = {
        "success": True,
        "generated_at": datetime.now().isoformat(),
        "trace_id": run_trace,
        "window": {"start_date": start_date, "end_date": end_date, "months": int(pol.months), "end_date_diag": end_date_diag},
        "policy": {
            "rebalance_mode": pol.rebalance_mode,
            "signal_horizon_trading_days": int(pol.signal_horizon_trading_days),
            "per_trader_horizon": dict(getattr(pol, "per_trader_horizon", {}) or {}),
            "deep_backtest_trader_types": list(pol.deep_backtest_trader_types),
            "week_stride": int(getattr(pol, "week_stride", 1) or 1),
            "initial_capital": float(pol.initial_capital),
            "commission": float(commission),
            "slippage": float(slippage),
            "cost_model_source": str(cost_model_source),
            "note": "组合层为“周调仓B”的深度验证：按自然周分段运行 RealDailyBacktestEngine 并周复利；"
            "该口径用于对比选股质量趋势，不会自动纳入生产。",
        },
        "selection_source": "history" if not recompute else "history_or_recompute",
        "trader_types": list(trader_types),
        "mode_policy": dict(mode_policy),
        "signal_weekly": signal_weekly,
        "deep_backtest_weekly": deep_bt,
        "experiments": experiments,
        "summary": summary,
        "recommendation": _recommend(
            summary,
            mode_policy=mode_policy,
            experiments=experiments,
            fairness_gate=compare_fairness_gate,
        ),
        "lgbm_ranker_manifest": lgbm_manifest,
        "lgbm_ranker_manifest_path": str((lgbm_manifest or {}).get("_resolved_manifest_path") or ""),
        "design_version": str((lgbm_manifest or {}).get("design_version") or ""),
        "training_profile_id": str((lgbm_manifest or {}).get("training_profile_id") or ""),
        "label_version": "per_trader" if label_version_by_trader else str((lgbm_manifest or {}).get("label_version") or "label_v2_open_open_h5"),
        "label_version_by_trader": dict(label_version_by_trader),
        "label_family_by_trader": dict(label_family_by_trader),
        "horizon_days_by_trader": dict(horizon_days_by_trader),
        "compare_scope_by_trader": dict(compare_scope_by_trader),
        "feature_set_version": str((lgbm_manifest or {}).get("feature_set_version") or "stock_selection_features_v2"),
        "training_env_ready": compare_fairness_gate.get("training_env_ready"),
        "training_env_status": str(compare_fairness_gate.get("training_env_status") or ""),
        "training_env_error": str(compare_fairness_gate.get("training_env_error") or ""),
        "lgbm_model_as_of_date": str(compare_fairness_gate.get("lgbm_model_as_of_date") or ""),
        "lgbm_model_stale_days": compare_fairness_gate.get("lgbm_model_stale_days"),
        "compare_fairness_gate": dict(compare_fairness_gate),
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
    # 性能优化（不改业务语义）：
    # - selection_runner=None 时，内部会走 _run_selection；若不传 ctx，会重复初始化
    #   UnifiedSymbolService / UnifiedDataManager / StockPool 等重对象，导致回放极慢且日志爆炸。
    # - 这里为本次回放生命周期构建一次 ctx 并复用（facts-only；仅性能提升）。
    runner_ctx = _build_runner_context(trace_id=str(trace_id)) if selection_runner is None else None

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

    def _dedup_keep_order(items: list[str], *, cap: int | None = None) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in [str(i).strip() for i in (items or []) if str(i).strip()]:
            if x in seen:
                continue
            seen.add(x)
            out.append(x)
            if cap is not None and len(out) >= int(cap):
                break
        return out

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
        cand_union_raw: list[str] = []
        cand_union_tradable: list[str] = []
        for tt in trader_types:
            try:
                with enforce_offline_env(reason="stock_selection_history_replay_sl", enabled=True):
                    if selection_runner is None:
                        res = _run_selection(
                            as_of_date=str(d),
                            trader_type=str(tt),
                            mode="sl",
                            trace_id=f"{trace_id}:{d}:{tt}:sl",
                            runner_ctx=runner_ctx,
                        )
                    else:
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
            # Facts-only: capture candidate universe used by the runner (supports ranker training from replay snapshots).
            if isinstance(res.get("candidate_universe"), list):
                cand = [str(x) for x in (res.get("candidate_universe") or []) if str(x).strip()]
                row["candidate_universe"] = cand
                cand_union_raw.extend(cand)
            if isinstance(res.get("candidate_universe_tradable"), list):
                kept = [str(x) for x in (res.get("candidate_universe_tradable") or []) if str(x).strip()]
                row["candidate_universe_tradable"] = kept
                cand_union_tradable.extend(kept)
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
                # Keep schema compatible with production snapshots:
                # top-level candidate_universe(_tradable) supports downstream ranker training.
                "candidate_universe": _dedup_keep_order(cand_union_raw, cap=600),
                "candidate_universe_tradable": _dedup_keep_order(cand_union_tradable, cap=600),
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
                        if selection_runner is None:
                            res = _run_selection(
                                as_of_date=str(d),
                                trader_type=str(tt),
                                mode="moe_shadow",
                                trace_id=f"{trace_id}:{d}:{tt}:moe_shadow",
                                runner_ctx=runner_ctx,
                            )
                        else:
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


def _try_get_local_stock_daily_max_date_yyyymmdd() -> str | None:
    """Best-effort local max_date_global from preflight SSOT; fallback to scanning raw snapshots."""
    p = RUNTIME_DIR / "local_market_data_preflight_last.json"
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                mx = raw.get("max_date_global")
                if isinstance(mx, str) and len(mx) >= 8 and mx[:8].isdigit():
                    return mx[:8]
        except Exception:
            pass

    # Fallback: scan raw daily snapshots (facts-only).
    try:
        from config.path_manager import PathManager

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        daily_dir = Path(raw_root) / "stock" / "stock_daily" / "daily"
        if not daily_dir.exists():
            return None
        snaps = sorted([p for p in daily_dir.glob("*_stock_daily.csv") if p.name[:8].isdigit()], key=lambda x: x.name)
        if not snaps:
            return None
        return snaps[-1].name[:8]
    except Exception:
        return None


def _resolve_effective_end_date(*, requested_end_dt: date, lookahead_trading_days: int) -> tuple[date, dict[str, Any]]:
    """Resolve effective report end_date so last weeks have enough forward data for label evaluation."""
    diag: dict[str, Any] = {
        "requested_end_date": str(requested_end_dt),
        "local_max_date_yyyymmdd": None,
        "clamped_end_date": None,
        "lookahead_trading_days": int(lookahead_trading_days),
        "effective_end_date": None,
        "reason": "requested",
    }

    end0 = requested_end_dt
    mx = _try_get_local_stock_daily_max_date_yyyymmdd()
    if mx is not None:
        diag["local_max_date_yyyymmdd"] = str(mx)
        try:
            mx_dt = datetime.strptime(str(mx)[:8], "%Y%m%d").date()
            if mx_dt < end0:
                end0 = mx_dt
                diag["reason"] = "clamped_to_local_max"
        except Exception:
            pass

    # Align to open days and shift backward by lookahead trading days (T+1 entry + H hold).
    try:
        with enforce_offline_env(reason="moe_weekly_compare_end_date_align", enabled=True):
            cal0 = ensure_trading_calendar_ready(
                start_date=(end0 - timedelta(days=365)).isoformat(),
                end_date=end0.isoformat(),
                context={"service": "stock_selection_moe_weekly_compare", "kind": "end_date_align"},
            )
        cal0 = [d for d in list(cal0 or []) if isinstance(d, str) and d <= end0.isoformat()]
        diag["calendar_days"] = int(len(cal0))
        if not cal0:
            diag["clamped_end_date"] = end0.isoformat()
            diag["effective_end_date"] = end0.isoformat()
            return end0, diag

        # Use the last open day <= end0 as the anchor.
        anchor = cal0[-1]
        k = int(max(0, lookahead_trading_days))
        if k <= 0:
            diag["clamped_end_date"] = str(anchor)
            diag["effective_end_date"] = str(anchor)
            return datetime.strptime(str(anchor), "%Y-%m-%d").date(), diag

        if len(cal0) <= k:
            # Not enough history to shift; keep earliest available (best-effort).
            eff = cal0[0]
            diag["reason"] = "insufficient_calendar_for_shift"
        else:
            eff = cal0[-1 - k]
            diag["reason"] = "shifted_by_lookahead"

        diag["clamped_end_date"] = str(anchor)
        diag["effective_end_date"] = str(eff)
        return datetime.strptime(str(eff), "%Y-%m-%d").date(), diag
    except Exception as exc:  # noqa: BLE001
        diag["reason"] = f"align_failed:{exc}"
        diag["clamped_end_date"] = end0.isoformat()
        diag["effective_end_date"] = end0.isoformat()
        return end0, diag


def _calc_equal_weight_turnover(prev: list[str] | None, curr: list[str] | None) -> dict[str, Any]:
    return _helper_calc_equal_weight_turnover(prev=prev, curr=curr)


def _apply_sticky_topk(
    *,
    prev: list[str] | None,
    curr: list[str] | None,
    keep_ratio: float,
) -> tuple[list[str], dict[str, Any]]:
    """在不引入打分/新模型的前提下，给 TopK 一个“粘性”以降低周换手。

    设计取舍：
    - 只依赖 prev/curr 两个 TopK 集合；不需要“完整排序/全量分数”，避免报告爆炸。
    - 本质是对“从排名到执行”的一个轻量稳定化层：优先保留上一周一部分标的，再用本周 TopK 补齐。
    - 该逻辑仅用于对比实验，不应直接进入生产选股（阶段一仍以 SSOT 口径对比为主）。
    """
    p = [str(x) for x in (prev or []) if str(x).strip()]
    c = [str(x) for x in (curr or []) if str(x).strip()]
    k = int(len(c))
    r = float(keep_ratio or 0.0)
    if k <= 0 or r <= 0.0 or prev is None:
        return list(c), {"status": "disabled_or_no_prev", "k": int(k), "keep_ratio": float(r), "keep_n": 0}

    keep_n = int(round(float(k) * float(min(1.0, max(0.0, r)))))
    keep_n = max(0, min(k, keep_n))
    kept = p[:keep_n]
    kept_set = set(kept)

    out: list[str] = []
    for x in kept:
        if x not in out:
            out.append(x)

    filled_from_curr = 0
    for x in c:
        if x in kept_set:
            continue
        if x in out:
            continue
        out.append(x)
        filled_from_curr += 1
        if len(out) >= k:
            break

    # 如果 curr 太短或去重后不足 k，则回填 prev 余量（保持 size 一致）
    if len(out) < k:
        for x in p[keep_n:]:
            if x in out:
                continue
            out.append(x)
            if len(out) >= k:
                break

    return out[:k], {
        "status": "ok",
        "k": int(k),
        "keep_ratio": float(r),
        "keep_n": int(keep_n),
        "kept_from_prev": int(len(kept)),
        "filled_from_curr": int(filled_from_curr),
    }


def _turnover_soft_cap(*, trader_type: str) -> float | None:
    """Stage-1 SSOT soft caps (`MY/fix-xuangu-2-archived-20260217.md` K8)."""
    tt = str(trader_type or "").lower().strip()
    if tt == "stable":
        return 0.30
    if tt == "trend":
        return 0.60
    if tt == "opportunistic":
        return 1.00
    if tt == "explorer":
        return 1.00
    return None


def _load_lgbm_ranker_manifest(*, manifest_path: str | None = None) -> dict[str, Any] | None:
    """Best-effort load a specific or latest LGBMRanker training manifest (facts-only)."""
    try:
        path: Path | None = None
        if isinstance(manifest_path, str) and manifest_path.strip():
            path = Path(manifest_path.strip())
            if not path.exists():
                return None
        else:
            d = RUNTIME_DIR / "stock_selection_lgbm_ranker"
            if not d.exists():
                return None
            paths = list(d.glob("*_lgbm_ranker_manifest__*.json"))
            if not paths:
                return None
            paths.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            path = paths[0]
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        out = dict(raw)
        out["_resolved_manifest_path"] = str(path.as_posix())
        return out
    except Exception:
        return None


def _try_load_latest_lgbm_ranker_manifest() -> dict[str, Any] | None:
    return _load_lgbm_ranker_manifest()


def _build_lgbm_selector_override_from_manifest(manifest: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        return {}

    raw_models = manifest.get("models")
    if not isinstance(raw_models, list):
        return {}

    model_paths: dict[str, str] = {}
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        if not bool(item.get("success")):
            continue
        trader_type = str(item.get("trader_type") or "").strip().lower()
        model_path = str(item.get("model_path") or "").strip()
        if not trader_type or not model_path:
            continue
        model_paths[trader_type] = model_path

    if not model_paths:
        return {}

    return {
        "lgbm_ranker_enabled": True,
        "lgbm_ranker_model_paths": dict(model_paths),
        "lgbm_ranker_manifest_path": str(manifest.get("_resolved_manifest_path") or ""),
        "lgbm_ranker_binding_job_id": str(manifest.get("job_id") or ""),
        "lgbm_ranker_binding_design_version": str(manifest.get("design_version") or ""),
        "lgbm_ranker_binding_feature_set_version": str(manifest.get("feature_set_version") or ""),
        "lgbm_ranker_binding_label_family_version": str(manifest.get("label_family_version") or ""),
        "lgbm_ranker_binding_training_profile_id": str(manifest.get("training_profile_id") or ""),
        "lgbm_ranker_binding_train_window_months": manifest.get("train_window_months"),
    }


def _try_load_latest_moe_training_entry() -> dict[str, Any] | None:
    try:
        path = RUNTIME_DIR / "moe_training_history.json"
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            for item in reversed(raw):
                if isinstance(item, dict):
                    return item
            return None
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


def _try_parse_dateish(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        if "T" in raw:
            return datetime.fromisoformat(raw).date()
        dt = parse_date_ymd(raw)
        return dt.date() if dt is not None else None
    except Exception:
        return None


def _build_compare_scope_by_trader(summary: dict[str, Any], *, min_weeks: int = 10) -> dict[str, Any]:
    out: dict[str, Any] = {}
    trader = (summary or {}).get("trader")
    if not isinstance(trader, dict):
        return out

    for tt, payload in trader.items():
        if not isinstance(payload, dict):
            continue
        sig_sl = payload.get("signal_sl") if isinstance(payload.get("signal_sl"), dict) else {}
        sig_lgbm = payload.get("signal_lgbm") if isinstance(payload.get("signal_lgbm"), dict) else {}
        deep_sl = payload.get("deep_sl") if isinstance(payload.get("deep_sl"), dict) else {}
        deep_lgbm = payload.get("deep_lgbm") if isinstance(payload.get("deep_lgbm"), dict) else {}
        signal_weeks = {
            "sl": int(sig_sl.get("weeks", 0) or 0),
            "lgbm": int(sig_lgbm.get("weeks", 0) or 0),
        }
        deep_weeks = {
            "sl": int(deep_sl.get("weeks", 0) or 0),
            "lgbm": int(deep_lgbm.get("weeks", 0) or 0),
        }
        if min(deep_weeks["sl"], deep_weeks["lgbm"]) >= int(min_weeks):
            scope = "deep-backtest"
            reason = "deep_backtest_available"
        elif min(signal_weeks["sl"], signal_weeks["lgbm"]) >= int(min_weeks):
            scope = "signal-only"
            reason = "deep_backtest_unavailable_or_insufficient"
        else:
            scope = "insufficient-evidence"
            reason = "signal_weeks_below_minimum"
        out[str(tt)] = {
            "scope": scope,
            "reason": reason,
            "signal_weeks": signal_weeks,
            "deep_weeks": deep_weeks,
            "min_weeks_required": int(min_weeks),
        }
    return out


def _build_compare_fairness_gate(
    *,
    lgbm_manifest: dict[str, Any] | None,
    latest_training_entry: dict[str, Any] | None,
    compare_end_date: str,
) -> dict[str, Any]:
    blocked_reasons: list[str] = []
    training_env_ready: bool | None = None
    training_env_error = ""
    training_env_status = "unknown"

    latest_training_as_of_date = ""
    latest_training_timestamp = ""
    if isinstance(latest_training_entry, dict):
        latest_training_as_of_date = str(latest_training_entry.get("as_of_date") or "")
        latest_training_timestamp = str(latest_training_entry.get("timestamp") or "")
        lgbm_node = latest_training_entry.get("lgbm_ranker")
        if isinstance(lgbm_node, dict):
            training_env_ready = bool(lgbm_node.get("success"))
            training_env_error = str(lgbm_node.get("error") or "")
            training_env_status = "ready" if training_env_ready else "latest_scheduled_lgbm_training_failed"
        else:
            training_env_status = "missing_lgbm_training_node"
    else:
        blocked_reasons.append("missing_moe_training_history")

    if training_env_ready is False:
        blocked_reasons.append("latest_scheduled_lgbm_training_failed")
    elif training_env_ready is None:
        blocked_reasons.append("training_env_readiness_unknown")

    lgbm_model_as_of_date = ""
    lgbm_model_timestamp = ""
    lgbm_model_stale_days: int | None = None
    if isinstance(lgbm_manifest, dict):
        lgbm_model_as_of_date = str(lgbm_manifest.get("as_of_date") or "")
        lgbm_model_timestamp = str(lgbm_manifest.get("timestamp") or lgbm_manifest.get("generated_at") or "")
    else:
        blocked_reasons.append("missing_lgbm_manifest")

    model_dt = _try_parse_dateish(lgbm_model_as_of_date)
    anchor_dt = _try_parse_dateish(latest_training_as_of_date) or _try_parse_dateish(compare_end_date)
    if model_dt is None:
        blocked_reasons.append("missing_lgbm_model_as_of_date")
    if anchor_dt is None:
        blocked_reasons.append("missing_compare_anchor_date")
    if model_dt is not None and anchor_dt is not None:
        lgbm_model_stale_days = int((anchor_dt - model_dt).days)
        if lgbm_model_stale_days < 0:
            lgbm_model_stale_days = 0
        if lgbm_model_stale_days > int(COMPARE_FAIRNESS_MAX_STALE_DAYS):
            blocked_reasons.append("lgbm_model_stale_vs_latest_training")

    blocked_reasons = list(dict.fromkeys([str(x) for x in blocked_reasons if str(x).strip()]))
    return {
        "status": "ready" if not blocked_reasons else "blocked",
        "blocked": bool(blocked_reasons),
        "blocked_reasons": blocked_reasons,
        "decision_impact": "block_promote_and_deprecate" if blocked_reasons else "none",
        "training_env_ready": training_env_ready,
        "training_env_status": training_env_status,
        "training_env_error": training_env_error,
        "latest_training_as_of_date": latest_training_as_of_date,
        "latest_training_timestamp": latest_training_timestamp,
        "lgbm_model_as_of_date": lgbm_model_as_of_date,
        "lgbm_model_timestamp": lgbm_model_timestamp,
        "lgbm_model_stale_days": lgbm_model_stale_days,
        "max_allowed_stale_days": int(COMPARE_FAIRNESS_MAX_STALE_DAYS),
        "compare_end_date": str(compare_end_date or ""),
    }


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


def _run_selection(
    *,
    as_of_date: str,
    trader_type: str,
    mode: str,
    trace_id: str,
    runner_ctx: _SelectionRunnerContext | None = None,
    selector_config_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """跑一次“选股输出”（只返回可回放摘要；不落盘、不改生产）。"""
    try:
        from strategies.stock_selector_moe import create_stock_selector
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            coerce_market_snapshot_df,
            filter_universe_tradable_as_of_snapshot,
            run_stock_selection,
        )
    except Exception as exc:  # pragma: no cover
        return {"success": False, "error": f"import_error:{exc}", "selected_symbols": []}

    ctx = runner_ctx or _build_runner_context(trace_id=str(trace_id))
    universe = list(ctx.universe or [])

    if not universe:
        return {"success": False, "error": "empty_universe", "selected_symbols": []}

    # 候选预收敛：优先复用 CandidateGeneration（更贴近生产链路），失败则回退到截断 SSOT。
    candidate_universe: list[str] = []
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
        from zservices.trading.candidate_generation_service import generate_candidates_by_trader

        stock_pool = ctx.stock_pool

        req_cg = CandidateGenerationRequest(
            as_of_date=str(as_of_date),
            universe_symbols=list(universe),
            trader_types=[str(trader_type)],
            max_candidates_by_trader={str(trader_type): 200},
            market_env=None,
            trace_id=str(trace_id),
        )
        if stock_pool is not None:
            cg_res = generate_candidates_by_trader(req_cg, stock_pool=stock_pool, config={})
        else:
            cg_res = None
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

    data_manager = ctx.data_manager
    try:
        market_data = data_manager.load_equity_market_data(as_of_date=str(as_of_date), universe=list(candidate_universe))
    except Exception as exc:
        return {"success": False, "error": f"load_market_data_failed:{exc}", "selected_symbols": []}

    # Facts-only: keep the universe actually used for loading market snapshot.
    # This is later used by replay snapshots to support ranker training.
    candidate_universe_raw = [str(x) for x in list(candidate_universe or []) if str(x).strip()]

    # 上移：recompute 模式也对齐生产链路，在生成选股快照之前先剔除“停牌/不可交易/数据陈旧”的标的。
    # 注意：这里只基于已加载的本地行情快照做 facts-only 判断，不触发任何下载。
    raw_universe_size = int(len(candidate_universe))
    universe_exclusions: dict[str, Any] | None = None
    snap = None
    try:
        snap = coerce_market_snapshot_df(market_data)
        from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

        yyyymmdd = str(as_of_date).replace("-", "")
        stk_limit = load_stk_limit_snapshot(yyyymmdd)
        suspended = load_suspend_snapshot(yyyymmdd)
        kept, excl_diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
            market_snapshot=snap,
            stk_limit=stk_limit,
            suspended=suspended,
            side="buy",
            price_field="open",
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

    # Facts-only: tradability-filtered universe actually used for selection.
    candidate_universe_tradable = [str(x) for x in list(candidate_universe or []) if str(x).strip()]

    # --- baselines: evidence only; no selector/model involved ---
    if mode in ("baseline_random", "baseline_amount"):
        topk = max(1, int(_topk_ssot_stage1(trader_type=str(trader_type))))
        cand = list(candidate_universe_tradable)
        if not cand:
            return {"success": False, "error": "empty_candidate_universe_tradable", "selected_symbols": []}
        k = int(min(topk, len(cand)))
        if k <= 0:
            return {"success": False, "error": "invalid_topk", "selected_symbols": []}

        selected: list[str] = []
        scores: list[float] = []
        diag2: dict[str, Any] = {"baseline": {"kind": str(mode), "topk": int(k), "candidate_count": int(len(cand))}}
        if mode == "baseline_random":
            # Include trace_id so callers can run multiple "batches" deterministically.
            seed = _stable_int_seed([str(trace_id), str(as_of_date), str(trader_type), str(mode)])
            picked = _pick_random_topk(symbols=cand, k=k, seed=seed)
            selected = list(picked)
            scores = [float(k - i) for i in range(len(selected))]
            diag2["baseline"]["seed"] = int(seed)
        else:
            # baseline_amount: pick the most liquid names (by amount) among the tradable candidate pool.
            try:
                import pandas as pd  # local import
            except Exception:
                pd = None  # type: ignore[assignment]
            if pd is not None and snap is not None:
                try:
                    # Ensure snapshot has symbol column for robust lookup.
                    df = snap
                    if "symbol" not in df.columns:
                        df = df.reset_index().rename(columns={"index": "symbol"})
                    work = df[["symbol", "amount"]].copy() if "amount" in df.columns else df[["symbol"]].copy()
                    work["symbol"] = work["symbol"].astype(str)
                    if "amount" in work.columns:
                        work["amount"] = work["amount"].apply(_safe_float)
                    m = {str(r["symbol"]): (_safe_float(r.get("amount")) or 0.0) for _, r in work.iterrows()}
                    selected = sorted(cand, key=lambda s: float(m.get(str(s), 0.0)), reverse=True)[:k]
                    scores = [float(m.get(str(s), 0.0)) for s in selected]
                    diag2["baseline"]["amount_missing"] = bool("amount" not in work.columns)
                except Exception as exc:
                    diag2["baseline"]["degraded"] = True
                    diag2["baseline"]["degrade_reason"] = f"amount_rank_error:{exc!s}"
                    selected = cand[:k]
                    scores = [float(k - i) for i in range(len(selected))]
            else:
                diag2["baseline"]["degraded"] = True
                diag2["baseline"]["degrade_reason"] = "pandas_missing"
                selected = cand[:k]
                scores = [float(k - i) for i in range(len(selected))]

        diag2.setdefault("topk_policy", {"source": "fix-xuangu-1.K3", "topk": int(k), "selected_full": int(len(cand))})
        return {
            "success": True,
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "mode": str(mode),
            "universe_size_raw": int(raw_universe_size),
            "universe_excluded_not_tradable": int(max(0, raw_universe_size - len(candidate_universe))),
            "universe_exclusions": dict(universe_exclusions or {}),
            "candidate_universe": list(candidate_universe_raw),
            "candidate_universe_tradable": list(candidate_universe_tradable),
            "selected_symbols": list(selected),
            "scores": list(scores),
            "used_moe": False,
            "diagnostics": diag2,
        }

    base_cfg: dict[str, Any] = {}
    if mode == "sl":
        base_cfg = {"use_moe": False, "supervised_enabled": True}
    elif mode == "lgbm_ranker":
        base_cfg = {"use_moe": False, "supervised_enabled": False, "lgbm_ranker_enabled": True}
    elif mode == "moe_shadow":
        base_cfg = {
            "use_moe": True,
            "moe_rollout_percentage": 100.0,
            "supervised_enabled": False,
            # 研究链路：避免 action gate 导致 shadow 长期为 0（不参与 recommendation）。
            "moe_shadow_mode": True,
            "moe_shadow_fallback_topk": 20,
        }
    else:
        return {"success": False, "error": f"unknown_mode:{mode}", "selected_symbols": []}

    if isinstance(selector_config_override, dict) and selector_config_override:
        base_cfg.update(selector_config_override)

    # Cache selector instances per mode to avoid repeatedly initializing heavy dependencies
    # (FundamentalAnalyzer, model loading, etc.) during long-window reports.
    cache_key = str(mode)
    if mode == "lgbm_ranker":
        bind_manifest_path = str(base_cfg.get("lgbm_ranker_manifest_path") or "").strip()
        bind_job_id = str(base_cfg.get("lgbm_ranker_binding_job_id") or "").strip()
        bind_key = bind_manifest_path or bind_job_id
        if bind_key:
            cache_key = f"{cache_key}:{bind_key}"
    selector = None
    try:
        selector = ctx.selector_cache.get(cache_key)
    except Exception:
        selector = None
    if selector is None:
        selector = create_stock_selector(base_cfg, data_manager=data_manager)
        try:
            ctx.selector_cache[cache_key] = selector
        except Exception:
            pass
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

    full_syms = list(res2.selected_symbols or [])
    full_scores = list(res2.scores or [])
    topk = max(1, min(_topk_ssot_stage1(trader_type=str(trader_type)), len(full_syms)))
    sel_syms = full_syms[:topk]
    sel_scores: list[float] = []
    if full_scores and len(full_scores) == len(full_syms):
        try:
            sel_scores = [float(x) for x in full_scores[:topk]]
        except Exception:
            sel_scores = []

    # Preserve full counts in diagnostics for auditability.
    diag2 = dict(res2.diagnostics or {})
    diag2.setdefault("topk_policy", {"source": "fix-xuangu-1.K3", "topk": int(topk), "selected_full": int(len(full_syms))})

    return {
        "success": True,
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "mode": str(mode),
        "universe_size_raw": int(raw_universe_size),
        "universe_excluded_not_tradable": int(max(0, raw_universe_size - len(candidate_universe))),
        "universe_exclusions": dict(universe_exclusions or {}),
        "candidate_universe": list(candidate_universe_raw),
        "candidate_universe_tradable": list(candidate_universe_tradable),
        "selected_symbols": list(sel_syms),
        "scores": list(sel_scores),
        "used_moe": bool(res2.used_moe),
        "diagnostics": diag2,
    }


def _calc_signal_quality(
    *,
    as_of_date: str,
    selected_symbols: list[str],
    entry_delay_days: int,
    horizon_days: int,
    commission: float,
    slippage: float,
) -> dict[str, Any]:
    from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

    mgr = get_local_unified_data_manager()
    labeled: list[float] = []
    labeled_amount: list[float | None] = []
    labeled_by_horizon: dict[int, list[float]] = {5: [], 10: [], 20: []}
    dropped = 0
    for sym in list(selected_symbols or []):
        try:
            base_dt = parse_date_ymd(as_of_date)
            if base_dt is None:
                dropped += 1
                continue
            lookback = 160  # best-effort; enough for 60d features + safety
            start = (base_dt - timedelta(days=int(lookback))).isoformat()
            end = (base_dt + timedelta(days=int(entry_delay_days) + int(horizon_days) + 30)).isoformat()
            df = mgr.get_stock_data(symbol=str(sym), start_date=str(start), end_date=end)
            y = build_open_to_open_return_label(
                ohlcv_df=df,
                as_of_date=str(as_of_date),
                entry_delay_days=int(entry_delay_days),
                horizon_days=int(horizon_days),
                commission=float(commission),
                slippage=float(slippage),
            )
            if y is None or (not math.isfinite(float(y))):
                dropped += 1
                continue
            labeled.append(float(y))
            for hz in (5, 10, 20):
                try:
                    y_h = build_open_to_open_return_label(
                        ohlcv_df=df,
                        as_of_date=str(as_of_date),
                        entry_delay_days=int(entry_delay_days),
                        horizon_days=int(hz),
                        commission=float(commission),
                        slippage=float(slippage),
                    )
                    if y_h is not None and math.isfinite(float(y_h)):
                        labeled_by_horizon[int(hz)].append(float(y_h))
                except Exception:
                    continue
            # Liquidity proxy: avg_amount_60d from v2 features (best-effort; used for bucketing).
            try:
                from share.utils.stock_selection_features_v2 import build_stock_selection_features_v2

                feats = build_stock_selection_features_v2(ohlcv_df=df, as_of_date=str(as_of_date))
                if isinstance(feats, dict) and "avg_amount_60d" in feats:
                    labeled_amount.append(float(feats.get("avg_amount_60d") or 0.0))
                else:
                    labeled_amount.append(None)
            except Exception:
                labeled_amount.append(None)
        except Exception:
            dropped += 1

    hit = sum(1 for v in labeled if v > 0.0)
    avg = float(sum(labeled) / len(labeled)) if labeled else 0.0
    # Distribution diagnostics (signal-layer only).
    skew = None
    q10 = q50 = q90 = None
    if labeled:
        try:
            arr = np.asarray(labeled, dtype=float)
            if arr.size >= 3:
                mu = float(arr.mean())
                sd = float(arr.std(ddof=0))
                if sd > 1e-12:
                    skew = float(((arr - mu) ** 3).mean() / (sd**3))
            q10 = float(np.quantile(arr, 0.10))
            q50 = float(np.quantile(arr, 0.50))
            q90 = float(np.quantile(arr, 0.90))
        except Exception:
            skew = None
            q10 = q50 = q90 = None

    # Liquidity buckets (best-effort; within-selected relative bucket).
    buckets: dict[str, Any] | None = None
    try:
        pairs = [(y, a) for y, a in zip(labeled, labeled_amount, strict=True) if a is not None]
        if pairs and len(pairs) >= 10:
            ys = np.asarray([float(x[0]) for x in pairs], dtype=float)
            am = np.asarray([float(x[1]) for x in pairs], dtype=float)
            p33 = float(np.quantile(am, 0.33))
            p66 = float(np.quantile(am, 0.66))
            out: dict[str, dict[str, float]] = {"low": {}, "mid": {}, "high": {}}
            for name, mask in (
                ("low", am <= p33),
                ("mid", (am > p33) & (am <= p66)),
                ("high", am > p66),
            ):
                sel = ys[mask]
                if sel.size <= 0:
                    out[name] = {"count": 0.0, "avg_forward_return": 0.0, "hit_rate": 0.0}
                else:
                    out[name] = {
                        "count": float(sel.size),
                        "avg_forward_return": float(sel.mean()),
                        "hit_rate": float((sel > 0.0).mean()),
                    }
            buckets = {"p33": p33, "p66": p66, "by_bucket": out}
    except Exception:
        buckets = None
    return {
        "selected_count": int(len(selected_symbols or [])),
        "labeled_count": int(len(labeled)),
        "dropped_count": int(dropped),
        "avg_forward_return": float(avg),
        "future_return_5d": float(sum(labeled_by_horizon[5]) / len(labeled_by_horizon[5])) if labeled_by_horizon[5] else None,
        "future_return_10d": float(sum(labeled_by_horizon[10]) / len(labeled_by_horizon[10])) if labeled_by_horizon[10] else None,
        "future_return_20d": float(sum(labeled_by_horizon[20]) / len(labeled_by_horizon[20])) if labeled_by_horizon[20] else None,
        "hit_rate": float(hit / len(labeled)) if labeled else 0.0,
        "forward_return_q10": q10,
        "forward_return_q50": q50,
        "forward_return_q90": q90,
        "forward_return_skew": skew,
        "liquidity_buckets": buckets,
    }


def _filter_symbols_with_full_week_data(*, symbols: list[str], week_start: str, week_end: str) -> list[str]:
    """过滤出在该周内满足 OHLCV 覆盖与交易日对齐的标的（避免引擎 fail-fast）。"""
    from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

    cal = ensure_trading_calendar_ready(start_date=str(week_start), end_date=str(week_end), context={"kind": "week"})
    cal_set = set(cal)
    if not cal_set:
        return []

    mgr = get_local_unified_data_manager()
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
    return _helper_equal_weight(symbols)


def _extract_engine_facts(v: Any) -> dict[str, Any]:
    return _helper_extract_engine_facts(v)


def _extract_engine_name(v: Any) -> str:
    return _helper_extract_engine_name(v)


def _extract_last_portfolio_value(raw: Any) -> float | None:
    return _helper_extract_last_portfolio_value(raw)


def _summarize_order_rejections(raw: Any) -> dict[str, Any]:
    return _helper_summarize_order_rejections(raw)


def _summarize(*, signal_weekly: dict[str, Any], deep_bt: dict[str, Any], policy: ComparePolicy) -> dict[str, Any]:
    out: dict[str, Any] = {"trader": {}}

    for tt, payload in (signal_weekly or {}).items():
        t: dict[str, Any] = {}
        for mode in ("sl", "lgbm", "moe"):
            key = str(mode)
            series = payload.get(str(mode))
            if not isinstance(series, list) or not series:
                t[f"signal_{key}"] = {"weeks": 0}
                continue
            vals = [float(x.get("avg_forward_return", 0.0) or 0.0) for x in series if isinstance(x, dict)]
            hits = [float(x.get("hit_rate", 0.0) or 0.0) for x in series if isinstance(x, dict)]
            q10s = [float(x.get("forward_return_q10", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("forward_return_q10") is not None]
            q50s = [float(x.get("forward_return_q50", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("forward_return_q50") is not None]
            q90s = [float(x.get("forward_return_q90", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("forward_return_q90") is not None]
            future_5d = [float(x.get("future_return_5d", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("future_return_5d") is not None]
            future_10d = [float(x.get("future_return_10d", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("future_return_10d") is not None]
            future_20d = [float(x.get("future_return_20d", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("future_return_20d") is not None]
            turns: list[float] = []
            for x in series:
                if not isinstance(x, dict):
                    continue
                tv = x.get("turnover")
                if isinstance(tv, dict):
                    try:
                        v = tv.get("turnover")
                        if v is None:
                            continue
                        turns.append(float(v))
                    except Exception:
                        continue
            skews: list[float] = []
            for x in series:
                if not isinstance(x, dict):
                    continue
                try:
                    v = x.get("forward_return_skew")
                    if v is None:
                        continue
                    skews.append(float(v))
                except Exception:
                    continue
            diag_up_probs: list[float] = []
            diag_downside_risks: list[float] = []
            diag_style_fits: list[float] = []
            diag_weeks = 0
            for x in series:
                if not isinstance(x, dict):
                    continue
                diag = x.get("selection_diagnostics")
                if not isinstance(diag, dict):
                    continue
                rows = diag.get("top_candidate_diagnostics")
                if not isinstance(rows, list) or not rows:
                    continue
                diag_weeks += 1
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    try:
                        v = row.get("score_up_prob")
                        if v is not None:
                            diag_up_probs.append(float(v))
                    except Exception:
                        pass
                    try:
                        v = row.get("score_downside_risk")
                        if v is not None:
                            diag_downside_risks.append(float(v))
                    except Exception:
                        pass
                    try:
                        v = row.get("score_style_fit")
                        if v is not None:
                            diag_style_fits.append(float(v))
                    except Exception:
                        pass
            cap = _turnover_soft_cap(trader_type=str(tt))
            turn_mean = float(sum(turns) / len(turns)) if turns else 0.0
            t[f"signal_{key}"] = {
                "weeks": int(len(series)),
                "avg_forward_return_mean": float(sum(vals) / len(vals)) if vals else 0.0,
                "future_return_5d_mean": float(sum(future_5d) / len(future_5d)) if future_5d else None,
                "future_return_10d_mean": float(sum(future_10d) / len(future_10d)) if future_10d else None,
                "future_return_20d_mean": float(sum(future_20d) / len(future_20d)) if future_20d else None,
                "hit_rate_mean": float(sum(hits) / len(hits)) if hits else 0.0,
                "forward_return_q10_mean": float(sum(q10s) / len(q10s)) if q10s else None,
                "forward_return_q50_mean": float(sum(q50s) / len(q50s)) if q50s else None,
                "forward_return_q90_mean": float(sum(q90s) / len(q90s)) if q90s else None,
                "turnover_mean": float(turn_mean),
                "turnover_soft_cap": float(cap) if cap is not None else None,
                "turnover_soft_cap_exceeded": bool(cap is not None and turns and turn_mean > float(cap)),
                "forward_return_skew_mean": float(sum(skews) / len(skews)) if skews else None,
                "diagnostic_weeks": int(diag_weeks),
                "score_up_prob_mean": float(sum(diag_up_probs) / len(diag_up_probs)) if diag_up_probs else None,
                "score_downside_risk_mean": float(sum(diag_downside_risks) / len(diag_downside_risks)) if diag_downside_risks else None,
                "score_style_fit_mean": float(sum(diag_style_fits) / len(diag_style_fits)) if diag_style_fits else None,
            }

        # deep backtest summary (only enabled for subset)
        bt = deep_bt.get(tt) if isinstance(deep_bt, dict) else None
        if isinstance(bt, dict):
            for mode in ("sl", "lgbm", "moe"):
                recs = bt.get(mode)
                if not isinstance(recs, list) or not recs:
                    t[f"deep_{mode}"] = {"weeks": 0}
                    continue
                ok = [r for r in recs if isinstance(r, dict) and not bool(r.get("skipped", False))]
                rets = [float(r.get("week_return", 0.0) or 0.0) for r in ok]
                total = 1.0
                for r in rets:
                    total *= (1.0 + float(r))
                # 简单风险刻画：最大回撤基于“周分段复利”的组合净值序列。
                eq = []
                for r in ok:
                    try:
                        v = r.get("final_value")
                        if v is None:
                            continue
                        eq.append(float(v))
                    except Exception:
                        continue
                mdd = 0.0
                peak: float | None = None
                for v in eq:
                    if peak is None or v > peak:
                        peak = v
                    if peak and peak > 0:
                        dd = (v - peak) / peak
                        if dd < mdd:
                            mdd = dd
                weekly_mean = float(sum(rets) / len(rets)) if rets else 0.0
                weekly_std = 0.0
                if len(rets) > 1:
                    var = float(sum((x - weekly_mean) ** 2 for x in rets) / float(len(rets) - 1))
                    weekly_std = float(var**0.5)

                # Rejection evidence: should be 0% when tradability filter works as intended.
                ord_total = 0
                ord_rej = 0
                ord_reasons: dict[str, int] = {}
                for r in ok:
                    orj = r.get("order_rejection") if isinstance(r, dict) else None
                    if not isinstance(orj, dict):
                        continue
                    try:
                        ord_total += int(orj.get("total_orders") or 0)
                        ord_rej += int(orj.get("rejected_orders") or 0)
                    except Exception:
                        continue
                    rr = orj.get("rejection_reasons")
                    if isinstance(rr, dict):
                        for k, v in rr.items():
                            try:
                                ord_reasons[str(k)] = int(ord_reasons.get(str(k), 0)) + int(v)
                            except Exception:
                                continue
                ord_rate = (float(ord_rej) / float(ord_total)) if ord_total > 0 else None
                # Deep turnover is still the weekly rebalance turnover (carried from selection evidence).
                # This is a key "可落地性" indicator when comparing models/baselines.
                d_turns: list[float] = []
                for r in ok:
                    tv = r.get("turnover") if isinstance(r, dict) else None
                    if not isinstance(tv, dict):
                        continue
                    try:
                        v = tv.get("turnover")
                        if v is None:
                            continue
                        d_turns.append(float(v))
                    except Exception:
                        continue
                d_turn_mean = float(sum(d_turns) / len(d_turns)) if d_turns else 0.0
                cap = _turnover_soft_cap(trader_type=str(tt))
                t[f"deep_{mode}"] = {
                    "weeks": int(len(ok)),
                    "weekly_return_mean": float(weekly_mean),
                    "weekly_return_std": float(weekly_std),
                    "total_return_compound": float(total - 1.0),
                    "max_drawdown": float(mdd),
                    "turnover_mean": float(d_turn_mean),
                    "turnover_soft_cap": float(cap) if cap is not None else None,
                    "turnover_soft_cap_exceeded": bool(cap is not None and d_turns and d_turn_mean > float(cap)),
                    "order_rejection": {
                        "total_orders": int(ord_total),
                        "rejected_orders": int(ord_rej),
                        "rejection_rate": float(ord_rate) if ord_rate is not None else None,
                        "rejection_reasons": {
                            k: int(v)
                            for k, v in sorted(ord_reasons.items(), key=lambda kv: (-kv[1], kv[0]))
                        },
                    },
                    "note": "周分段复利(周调仓B)；用于对比趋势，不自动纳入生产。",
                }

        out["trader"][tt] = t

    out["policy"] = {
        "months": int(policy.months),
        "week_stride": int(policy.week_stride),
        "signal_entry_delay_days": int(policy.signal_entry_delay_days),
        "signal_horizon_trading_days": int(policy.signal_horizon_trading_days),
        "per_trader_horizon": dict(getattr(policy, "per_trader_horizon", {}) or {}),
        "deep_backtest_trader_types": list(policy.deep_backtest_trader_types),
    }
    return out


def _summarize_experiment(
    *,
    signal_weekly: dict[str, list[dict[str, Any]]],
    deep_weekly: dict[str, list[dict[str, Any]]] | None,
    policy: ComparePolicy,
) -> dict[str, Any]:
    """Summarize an experiment that has a single mode series per trader_type.

    This avoids reusing the SL/LGBM/MoE fixed-mode summarizer and keeps labels explicit.
    """

    def _summ_sig(series: list[dict[str, Any]], *, trader_type: str) -> dict[str, Any]:
        if not isinstance(series, list) or not series:
            return {"weeks": 0}
        vals = [float(x.get("avg_forward_return", 0.0) or 0.0) for x in series if isinstance(x, dict)]
        hits = [float(x.get("hit_rate", 0.0) or 0.0) for x in series if isinstance(x, dict)]
        q10s = [float(x.get("forward_return_q10", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("forward_return_q10") is not None]
        q50s = [float(x.get("forward_return_q50", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("forward_return_q50") is not None]
        q90s = [float(x.get("forward_return_q90", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("forward_return_q90") is not None]
        future_5d = [float(x.get("future_return_5d", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("future_return_5d") is not None]
        future_10d = [float(x.get("future_return_10d", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("future_return_10d") is not None]
        future_20d = [float(x.get("future_return_20d", 0.0) or 0.0) for x in series if isinstance(x, dict) and x.get("future_return_20d") is not None]
        turns: list[float] = []
        for x in series:
            if not isinstance(x, dict):
                continue
            tv = x.get("turnover")
            if isinstance(tv, dict):
                try:
                    v = tv.get("turnover")
                    if v is None:
                        continue
                    turns.append(float(v))
                except Exception:
                    continue
        skews: list[float] = []
        for x in series:
            if not isinstance(x, dict):
                continue
            try:
                v = x.get("forward_return_skew")
                if v is None:
                    continue
                skews.append(float(v))
            except Exception:
                continue
        cap = _turnover_soft_cap(trader_type=str(trader_type))
        turn_mean = float(sum(turns) / len(turns)) if turns else 0.0
        return {
            "weeks": int(len(series)),
            "avg_forward_return_mean": float(sum(vals) / len(vals)) if vals else 0.0,
            "future_return_5d_mean": float(sum(future_5d) / len(future_5d)) if future_5d else None,
            "future_return_10d_mean": float(sum(future_10d) / len(future_10d)) if future_10d else None,
            "future_return_20d_mean": float(sum(future_20d) / len(future_20d)) if future_20d else None,
            "hit_rate_mean": float(sum(hits) / len(hits)) if hits else 0.0,
            "forward_return_q10_mean": float(sum(q10s) / len(q10s)) if q10s else None,
            "forward_return_q50_mean": float(sum(q50s) / len(q50s)) if q50s else None,
            "forward_return_q90_mean": float(sum(q90s) / len(q90s)) if q90s else None,
            "turnover_mean": float(turn_mean),
            "turnover_soft_cap": float(cap) if cap is not None else None,
            "turnover_soft_cap_exceeded": bool(cap is not None and turns and turn_mean > float(cap)),
            "forward_return_skew_mean": float(sum(skews) / len(skews)) if skews else None,
        }

    def _summ_deep(recs: list[dict[str, Any]] | None, *, trader_type: str) -> dict[str, Any]:
        if not isinstance(recs, list) or not recs:
            return {"weeks": 0}
        ok = [r for r in recs if isinstance(r, dict) and not bool(r.get("skipped", False))]
        rets = [float(r.get("week_return", 0.0) or 0.0) for r in ok]
        total = 1.0
        for r in rets:
            total *= (1.0 + float(r))
        eq = []
        for r in ok:
            try:
                v = r.get("final_value")
                if v is None:
                    continue
                eq.append(float(v))
            except Exception:
                continue
        mdd = 0.0
        peak: float | None = None
        for v in eq:
            if peak is None or v > peak:
                peak = v
            if peak and peak > 0:
                dd = (v - peak) / peak
                if dd < mdd:
                    mdd = dd
        weekly_mean = float(sum(rets) / len(rets)) if rets else 0.0
        weekly_std = 0.0
        if len(rets) > 1:
            var = float(sum((x - weekly_mean) ** 2 for x in rets) / float(len(rets) - 1))
            weekly_std = float(var**0.5)

        ord_total = 0
        ord_rej = 0
        ord_reasons: dict[str, int] = {}
        for r in ok:
            orj = r.get("order_rejection") if isinstance(r, dict) else None
            if not isinstance(orj, dict):
                continue
            try:
                ord_total += int(orj.get("total_orders") or 0)
                ord_rej += int(orj.get("rejected_orders") or 0)
            except Exception:
                continue
            rr = orj.get("rejection_reasons")
            if isinstance(rr, dict):
                for k, v in rr.items():
                    try:
                        ord_reasons[str(k)] = int(ord_reasons.get(str(k), 0)) + int(v)
                    except Exception:
                        continue
        ord_rate = (float(ord_rej) / float(ord_total)) if ord_total > 0 else None
        d_turns: list[float] = []
        for r in ok:
            tv = r.get("turnover") if isinstance(r, dict) else None
            if not isinstance(tv, dict):
                continue
            try:
                v = tv.get("turnover")
                if v is None:
                    continue
                d_turns.append(float(v))
            except Exception:
                continue
        d_turn_mean = float(sum(d_turns) / len(d_turns)) if d_turns else 0.0
        cap = _turnover_soft_cap(trader_type=str(trader_type))
        return {
            "weeks": int(len(ok)),
            "weekly_return_mean": float(weekly_mean),
            "weekly_return_std": float(weekly_std),
            "total_return_compound": float(total - 1.0),
            "max_drawdown": float(mdd),
            "turnover_mean": float(d_turn_mean),
            "turnover_soft_cap": float(cap) if cap is not None else None,
            "turnover_soft_cap_exceeded": bool(cap is not None and d_turns and d_turn_mean > float(cap)),
            "order_rejection": {
                "total_orders": int(ord_total),
                "rejected_orders": int(ord_rej),
                "rejection_rate": float(ord_rate) if ord_rate is not None else None,
                "rejection_reasons": {
                    k: int(v) for k, v in sorted(ord_reasons.items(), key=lambda kv: (-kv[1], kv[0]))
                },
            },
            "note": "周分段复利(周调仓B)；用于对比趋势，不自动纳入生产。",
        }

    out: dict[str, Any] = {"trader": {}, "policy": {}}
    for tt, series in (signal_weekly or {}).items():
        out["trader"][str(tt)] = {"signal": _summ_sig(list(series or []), trader_type=str(tt))}
        if deep_weekly is not None:
            out["trader"][str(tt)]["deep"] = _summ_deep((deep_weekly or {}).get(str(tt)), trader_type=str(tt))
    out["policy"] = {
        "months": int(policy.months),
        "week_stride": int(policy.week_stride),
        "signal_entry_delay_days": int(policy.signal_entry_delay_days),
        "signal_horizon_trading_days": int(policy.signal_horizon_trading_days),
        "per_trader_horizon": dict(getattr(policy, "per_trader_horizon", {}) or {}),
        "deep_backtest_trader_types": list(policy.deep_backtest_trader_types),
    }
    return out


def _attach_equal_weight_excess_metrics(*, summary: dict[str, Any], experiments: dict[str, Any] | None) -> None:
    baseline_summary = (
        (((experiments or {}).get("baseline_equal_weight_candidate_pool") or {}).get("summary") or {}).get("trader")
        if isinstance(experiments, dict)
        else None
    )
    if not isinstance(baseline_summary, dict):
        return

    def _apply(target_signal: dict[str, Any] | None, baseline_signal: dict[str, Any] | None) -> None:
        if not isinstance(target_signal, dict) or not isinstance(baseline_signal, dict):
            return
        for hz in (5, 10, 20):
            target_key = f"future_return_{hz}d_mean"
            base_val = baseline_signal.get(target_key)
            cur_val = target_signal.get(target_key)
            if base_val is None or cur_val is None:
                continue
            try:
                target_signal[f"future_excess_return_vs_equal_weight_{hz}d_mean"] = float(cur_val) - float(base_val)
                target_signal[f"equal_weight_candidate_pool_future_return_{hz}d_mean"] = float(base_val)
            except Exception:
                continue

    trader_summary = (summary or {}).get("trader")
    if isinstance(trader_summary, dict):
        for tt, payload in trader_summary.items():
            if not isinstance(payload, dict):
                continue
            baseline_signal = ((baseline_summary.get(str(tt)) or {}).get("signal")) if isinstance(baseline_summary.get(str(tt)), dict) else None
            for key in ("signal_sl", "signal_lgbm", "signal_moe"):
                _apply(payload.get(key), baseline_signal)

    if not isinstance(experiments, dict):
        return
    for name, exp in experiments.items():
        if str(name) == "baseline_equal_weight_candidate_pool" or not isinstance(exp, dict):
            continue
        exp_trader = ((exp.get("summary") or {}).get("trader")) if isinstance(exp.get("summary"), dict) else None
        if not isinstance(exp_trader, dict):
            continue
        for tt, payload in exp_trader.items():
            if not isinstance(payload, dict):
                continue
            baseline_signal = ((baseline_summary.get(str(tt)) or {}).get("signal")) if isinstance(baseline_summary.get(str(tt)), dict) else None
            _apply(payload.get("signal"), baseline_signal)


def _recommend(
    summary: dict[str, Any],
    *,
    mode_policy: dict[str, Any] | None = None,
    experiments: dict[str, Any] | None = None,
    fairness_gate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """给出“是否建议申请纳入生产”的提示（只提示，不自动切换）。

    注意：本函数必须坚持 SSOT compare 的主口径，避免另起一套评估体系。
    但在“stable 低换手语义”下，turnover gate 需要与 sticky TopK 的证据口径一致，
    否则会出现“主报告判超换手、sticky 证据却未超”的自相矛盾。
    """
    _ = mode_policy
    rec: dict[str, Any] = {"decision": "keep_shadow", "reason": "insufficient_evidence", "evidence": {}}

    trader = (summary or {}).get("trader")
    if not isinstance(trader, dict):
        return rec

    # DoD-C4: 有效周数（信号评估）>= 10；否则只能保持 shadow。
    min_weeks = 10

    # 优先使用 deep backtest（更贴近真实执行）；若不存在或周数不足，则退化为 signal-only 规则。
    promote_edge = 0.01
    deprecate_edge = 0.03
    mdd_tolerance = 0.02

    considered: list[str] = []
    wins = 0
    losses = 0
    neutrals = 0
    turnover_blocked: list[str] = []
    turnover_gate_source_by_trader: dict[str, str] = {}
    evidence: dict[str, Any] = {}

    def _classify_by_deep(*, deep_sl: dict[str, Any], deep_lgbm: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
        try:
            w_l = int(deep_lgbm.get("weeks", 0) or 0)
            w_s = int(deep_sl.get("weeks", 0) or 0)
        except Exception:
            return None
        if min(w_l, w_s) < min_weeks:
            return None
        try:
            lgbm_ret = float(deep_lgbm.get("total_return_compound", 0.0) or 0.0)
            sl_ret = float(deep_sl.get("total_return_compound", 0.0) or 0.0)
            lgbm_mdd = float(deep_lgbm.get("max_drawdown", 0.0) or 0.0)
            sl_mdd = float(deep_sl.get("max_drawdown", 0.0) or 0.0)
        except Exception:
            return None
        edge = float(lgbm_ret - sl_ret)
        mdd_delta = float(lgbm_mdd - sl_mdd)
        # "win" requires both return edge and not significantly worse drawdown.
        if (lgbm_ret >= sl_ret + promote_edge) and (lgbm_mdd >= sl_mdd - mdd_tolerance):
            return "win", {
                "deep_total_return_compound": {"sl": sl_ret, "lgbm": lgbm_ret, "edge": edge},
                "deep_max_drawdown": {"sl": sl_mdd, "lgbm": lgbm_mdd, "delta": mdd_delta},
                "deep_weeks": {"sl": int(w_s), "lgbm": int(w_l)},
            }
        if lgbm_ret <= sl_ret - deprecate_edge:
            return "loss", {
                "deep_total_return_compound": {"sl": sl_ret, "lgbm": lgbm_ret, "edge": edge},
                "deep_max_drawdown": {"sl": sl_mdd, "lgbm": lgbm_mdd, "delta": mdd_delta},
                "deep_weeks": {"sl": int(w_s), "lgbm": int(w_l)},
            }
        return "neutral", {
            "deep_total_return_compound": {"sl": sl_ret, "lgbm": lgbm_ret, "edge": edge},
            "deep_max_drawdown": {"sl": sl_mdd, "lgbm": lgbm_mdd, "delta": mdd_delta},
            "deep_weeks": {"sl": int(w_s), "lgbm": int(w_l)},
        }

    def _classify_by_signal(*, sig_sl: dict[str, Any], sig_lgbm: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
        try:
            w_l = int(sig_lgbm.get("weeks", 0) or 0)
            w_s = int(sig_sl.get("weeks", 0) or 0)
        except Exception:
            return None
        if min(w_l, w_s) < min_weeks:
            return None
        try:
            lgbm_avg = float(sig_lgbm.get("avg_forward_return_mean", 0.0) or 0.0)
            sl_avg = float(sig_sl.get("avg_forward_return_mean", 0.0) or 0.0)
            lgbm_hit = float(sig_lgbm.get("hit_rate_mean", 0.0) or 0.0)
            sl_hit = float(sig_sl.get("hit_rate_mean", 0.0) or 0.0)
            lgbm_q10 = _safe_float(sig_lgbm.get("forward_return_q10_mean"))
            sl_q10 = _safe_float(sig_sl.get("forward_return_q10_mean"))
            lgbm_q90 = _safe_float(sig_lgbm.get("forward_return_q90_mean"))
            sl_q90 = _safe_float(sig_sl.get("forward_return_q90_mean"))
        except Exception:
            return None
        edge = float(lgbm_avg - sl_avg)
        q10_edge = None if lgbm_q10 is None or sl_q10 is None else float(lgbm_q10 - sl_q10)
        q90_edge = None if lgbm_q90 is None or sl_q90 is None else float(lgbm_q90 - sl_q90)
        promote_edge_sig = 0.001
        downside_ok = bool(q10_edge is None or q10_edge >= -0.001)
        upside_or_hit_ok = bool((lgbm_hit >= sl_hit) or (q90_edge is not None and q90_edge >= 0.001))
        if (edge >= promote_edge_sig) and downside_ok and upside_or_hit_ok:
            verdict = "win"
        elif edge <= -0.001:
            verdict = "loss"
        else:
            verdict = "neutral"
        return verdict, {
            "signal_avg_forward_return_mean": {"sl": sl_avg, "lgbm": lgbm_avg, "edge": edge},
            "signal_hit_rate_mean": {"sl": sl_hit, "lgbm": lgbm_hit, "edge": float(lgbm_hit - sl_hit)},
            "signal_forward_return_q10_mean": {"sl": sl_q10, "lgbm": lgbm_q10, "edge": q10_edge},
            "signal_forward_return_q90_mean": {"sl": sl_q90, "lgbm": lgbm_q90, "edge": q90_edge},
            "signal_weeks": {"sl": int(w_s), "lgbm": int(w_l)},
            "note": "signal-only 证据：同时看平均收益、命中率、左尾风险(q10)与右尾弹性(q90)；缺少 deep backtest 时仅供方向性参考。",
        }

    for tt, tp in trader.items():
        if not isinstance(tp, dict):
            continue
        sig_lgbm = tp.get("signal_lgbm")
        sig_sl = tp.get("signal_sl")
        if not isinstance(sig_lgbm, dict) or not isinstance(sig_sl, dict):
            continue

        # Turnover gate:
        # - stable：以 sticky TopK（若存在）作为低换手主语义的门禁口径来源（避免“假门禁”）。
        # - 其他 trader：沿用主 summary 口径。
        # 该 gate 仅用于阻止 promote，不应阻止 deprecate（否则会掩盖“模型明显更差”的事实）。
        gate_exceeded = bool(sig_lgbm.get("turnover_soft_cap_exceeded", False))
        turnover_gate_source_by_trader[str(tt)] = "summary.signal_lgbm"
        if str(tt) == "stable" and isinstance(experiments, dict):
            try:
                exp = experiments.get("lgbm_sticky_topk") or {}
                exp_sum = (exp.get("summary") or {}).get("trader") or {}
                exp_st = exp_sum.get("stable") or {}
                exp_sig = exp_st.get("signal_lgbm")
                if isinstance(exp_sig, dict) and "turnover_soft_cap_exceeded" in exp_sig:
                    gate_exceeded = bool(exp_sig.get("turnover_soft_cap_exceeded", False))
                    turnover_gate_source_by_trader[str(tt)] = "experiments.lgbm_sticky_topk.summary.trader.stable.signal_lgbm"
            except Exception:
                # Best-effort: fallback to summary gate.
                pass
        if gate_exceeded:
            turnover_blocked.append(str(tt))

        deep_lgbm = tp.get("deep_lgbm")
        deep_sl = tp.get("deep_sl")
        verdict_payload: tuple[str, dict[str, Any]] | None = None
        if isinstance(deep_lgbm, dict) and isinstance(deep_sl, dict):
            verdict_payload = _classify_by_deep(deep_sl=deep_sl, deep_lgbm=deep_lgbm)
        if verdict_payload is None:
            verdict_payload = _classify_by_signal(sig_sl=sig_sl, sig_lgbm=sig_lgbm)
        if verdict_payload is None:
            # Not enough data for this trader; skip it.
            evidence[str(tt)] = {"status": "insufficient_weeks_or_missing"}
            continue

        verdict, payload = verdict_payload
        considered.append(str(tt))
        evidence[str(tt)] = {"verdict": str(verdict), **dict(payload)}
        if verdict == "win":
            wins += 1
        elif verdict == "loss":
            losses += 1
        else:
            neutrals += 1

    if len(considered) < 2:
        rec["reason"] = "insufficient_trader_coverage"
        rec["evidence"] = {
            "considered_traders": list(considered),
            "min_weeks": int(min_weeks),
            "fairness_gate": dict(fairness_gate or {}),
            "by_trader": evidence,
        }
        return rec

    # Majority / super-majority rule:
    # - Promote only if >= 3/4 traders "win" and no trader "loss", and no turnover gate hit.
    # - Deprecate only if >= 3/4 traders "loss" and no trader "win".
    # Otherwise keep shadow.
    n = int(len(considered))
    promote_required = int(math.ceil(0.75 * float(n)))
    deprecate_required = int(math.ceil(0.75 * float(n)))
    votes = {"considered": n, "wins": int(wins), "losses": int(losses), "neutrals": int(neutrals), "required": int(promote_required)}

    if bool((fairness_gate or {}).get("blocked")):
        return {
            "decision": "keep_shadow",
            "reason": "compare_fairness_gate_blocked",
            "evidence": {
                "votes": votes,
                "fairness_gate": dict(fairness_gate or {}),
                "turnover_gate_source_by_trader": dict(turnover_gate_source_by_trader),
                "by_trader": evidence,
            },
        }

    # Gate semantics: turnover gate blocks promote only, not deprecate.
    if (losses >= deprecate_required) and (wins == 0):
        return {
            "decision": "propose_deprecate",
            "reason": "lgbm_underperforms_sl_on_multi_trader_vote",
            "evidence": {
                "votes": votes,
                "turnover_gate": {
                    "status": "warning" if turnover_blocked else "ok",
                    "blocked_traders": list(sorted(set(turnover_blocked))),
                    "source_by_trader": dict(turnover_gate_source_by_trader),
                    "note": "turnover gate 不阻断 deprecate；仅用于阻止在高换手噪声下 promote。",
                },
                "by_trader": evidence,
            },
        }

    if turnover_blocked:
        return {
            "decision": "keep_shadow",
            "reason": "turnover_exceeds_soft_cap_some_traders",
            "evidence": {
                "votes": votes,
                "turnover_blocked_traders": list(sorted(set(turnover_blocked))),
                "turnover_gate_source_by_trader": dict(turnover_gate_source_by_trader),
                "by_trader": evidence,
            },
        }

    if (wins >= promote_required) and (losses == 0):
        return {"decision": "propose_promote", "reason": "lgbm_outperforms_sl_on_multi_trader_vote", "evidence": {"votes": votes, "by_trader": evidence}}
    return {"decision": "keep_shadow", "reason": "mixed_results_across_traders", "evidence": {"votes": votes, "by_trader": evidence}}

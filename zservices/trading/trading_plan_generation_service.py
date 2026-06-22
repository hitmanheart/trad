"""
文件路径：zservices/trading/trading_plan_generation_service.py
文件名：trading_plan_generation_service.py
主要功能/职责：提供“交易计划生成”的稳定 canonical 入口（供 TRADER_PLAN_EXPORT 任务使用）。
"""

from __future__ import annotations

# 维护性约束（强建议）：
# - 本文件是 production-facing 的稳定 import surface（tests/tools/scheduler/UI 都会直接引用）。
# - 任何新增的大段实现请优先放入 `trading_plan_generation_service_modules/`，并在此保留 thin wrapper。
# - 目标：避免后续修订把主文件再次“越改越大”，保证可回滚/可定位/可测试。
#
# 模块归属导航（B 阶段约束，防再次膨胀）：
# - 入口编排：trading_plan_generation_service_modules/trading_plan_generation_service_generate.py
# - MarketEnv 证据/建议：trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py
# - 当日限额/策略覆盖：trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py
# - 本地 preflight/auto-exclusions：trading_plan_generation_service_modules/trading_plan_generation_service_auto_exclusions.py
# - 本地波动率证据：trading_plan_generation_service_modules/trading_plan_generation_service_volatility_evidence.py
# - Governed inverse-vol sizing：trading_plan_generation_service_modules/trading_plan_generation_service_inverse_vol_governance.py
# - Team signals 融合：trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py
# - Team diagnostics：trading_plan_generation_service_modules/trading_plan_generation_service_team_diagnostics.py
# - Orders 构建：trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py
import weakref
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from zservices.trading.trading_plan_generation_runtime import TradingPlanGenerationRuntime
from zservices.trading.trading_plan_generation_shared import (
    attach_contract_validation,
    attach_snapshot_universe_exclusions_to_plan_diagnostics,
    build_cost_model_snapshot,
    build_plan_summary,
    build_signals_summary,
    date_minus_days,
    dedup_keep_order,
    ensure_dir,
    extract_excluded_symbols_from_plan_inputs_payload,
    extract_stock_selection_snapshot_path,
    filter_stock_selection_snapshot_excluding_symbols,
    governed_plan_path_for,
    held_add_experiment_plan_path_for,
    plan_path_for,
    resolve_cost_model,
    to_jsonable,
    try_load_json,
    try_read_json_dict,
)

_RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


@dataclass(frozen=True)
class TradingPlanGenerationConfig:
    """交易计划生成配置（最小稳定口径）。"""

    total_value_default: float = 100000.0
    max_position_size: float = 0.1
    target_gross_exposure: float = 1.0
    # Long-term (B): cap the total gross exposure (paper lane default). This is NOT a fixed "market exposure";
    # it becomes the upper bound for the learned/policy-driven target exposure for the day.
    exposure_cap: float = 0.9
    # Phase B: CandidatePool != orders. Keep per-trader orders bounded/executable.
    max_orders_per_trader: int = 3
    # Dynamic order cap upper bound (avoid order explosion when target exposure is high and max_position_size is low).
    max_orders_per_trader_cap: int = 15
    # Phase B3-2: trader signals are derived from local OHLCV; cap how many
    # candidate symbols we evaluate per trader (this is NOT order count).
    max_candidate_eval_per_trader: int = 60
    # Calendar lookback window for loading local OHLCV when generating trader signals.
    candidate_ohlcv_lookback_days: int = 180
    trader_rl_serving_registry_path: str = "runtime_data/trader_rl_incumbent_registry.json"
    # Phase 6 / Step C minimal shadow: keep formal RL mainline unchanged; only attach a local compare
    # summary for "remove readonly_candidate_for_rl field visibility" when explicitly enabled.
    rl_serving_readonly_candidate_shadow_field: str = "off"  # off|selection_scores_raw|effective_scores|effective_scores_rank_based|ranked_symbols
    # H3 held behavior formal apply is off by class default; SSOT may enable guarded runtime modes.
    # all_held_signals applies H3 to eligible held signals across all formal traders.
    h3_formal_apply_mode: str = "off"  # off|single_stable_signal|stable_held_signals|all_held_signals
    # Local-only data preflight (long-term default): prevent "short history" or missing-market-data symbols
    # from silently entering the plan generation chain.
    enable_local_market_data_preflight: bool = True
    # "短股"阈值：最多允许 N 只“历史覆盖不足”的股票被剔除；超过则 fail-fast（避免输出误导性计划）。
    local_market_data_max_insufficient_history_symbols: int = 2
    # "数据落后"阈值：最多允许 N 只股票的 max_date < as_of_date（例如个别 symbol 未及时更新）被剔除；
    # 超过则 fail-fast（避免输出基于不完整本地 SSOT 的误导性产物）。
    local_market_data_max_behind_symbols: int = 2
    # Phase B2: evidence-driven arbitration (local SSOT only).
    enable_offline_eval_weights: bool = True
    offline_eval_report_path: str = "runtime_data/trading_plan_offline_eval_last.json"
    offline_eval_horizon: int = 60
    # If offline-eval evidence is too stale vs the current as_of_date, ignore it (facts-only safeguard).
    offline_eval_max_staleness_trading_days: int = 10
    # If offline-eval evidence is missing/stale, carry-forward the last applied weights for up to this many
    # *trading days*. Beyond the limit, fall back to equal-weight and require fresh evidence.
    offline_eval_carry_forward_max_staleness_trading_days: int = 30
    # Evidence quality gate: when offline-eval is present but too weak (short window / partial data / missing days),
    # do NOT overwrite last weights; instead carry-forward last applied weights.
    offline_eval_min_evidence_quality: float = 0.7
    offline_eval_min_data_quality: float = 0.9
    offline_eval_min_plan_coverage: float = 0.9
    # Allow at most N traders to have low evidence/data/coverage quality without blocking the whole update.
    # Rationale: an "explorer" trader may legitimately have partial local data; we still want stable/trend/opportunistic
    # weights to update based on solid evidence rather than being blocked by one noisy lane.
    offline_eval_max_low_quality_traders: int = 1
    # Weight smoothing to reduce churn: w = alpha*new + (1-alpha)*prev, then apply per-update delta cap.
    offline_eval_weight_ema_alpha: float = 0.2
    offline_eval_weight_max_delta_per_update: float = 0.1
    # Optional research isolation: formal default writes to runtime_data/trading_plan_arbitration_weights_*.
    # Sandbox compare callers may override this to avoid polluting formal carry-forward weights.
    arbitration_weights_last_path_override: str | None = None
    arbitration_weights_history_dir_override: str | None = None
    # Phase B3-x: MarketEnv -> trader weight policy (monitoring-only by default).
    # - off: do not load/apply policy; only offline-eval weights are used.
    # - shadow: load policy and record what would happen, but do NOT change weights.
    # - apply: apply multipliers to the already-smoothed offline-eval weights (bounded by clip + gates).
    market_env_weight_policy_mode: str = "off"  # off|shadow|apply
    market_env_weight_policy_path: str = "runtime_data/market_env_trader_weight_policy_last.json"
    market_env_weight_policy_min_samples: int = 5
    market_env_weight_policy_clip: float = 0.25
    # Freshness gate: if the calibrated policy is too old vs the current as_of_date,
    # we should not suggest/apply it (avoid stale evidence driving decisions).
    # 0 disables the gate. Units: calendar days (best-effort, local-only).
    market_env_weight_policy_max_window_end_lag_days: int = 21
    # Phase C3: cost model SSOT (keep consistent with offline eval/backtest).
    commission: float | None = None
    slippage: float | None = None
    cost_model_id: str = "cn_a_stock_v0"
    # Explicit research/compare overrides. These are intentionally not loaded
    # from config SSOT; callers must opt in per invocation.
    position_sizing_mode_requested_override: str | None = None
    position_sizing_apply_mode_requested_override: str | None = None
    position_sizing_candidate_behavior_allowed_override: bool | None = None
    rebalance_scheduler_mode_requested_override: str | None = None
    rebalance_scheduler_apply_mode_requested_override: str | None = None
    rebalance_scheduler_candidate_behavior_allowed_override: bool | None = None
    rebalance_scheduler_max_trade_fraction_per_day_override: float | None = None
    exit_policy_apply_mode_requested_override: str | None = None
    exit_policy_horizon_days_override: int | None = None
    exit_policy_require_ack_override: bool | None = None
    exit_policy_calibration_path_override: str | None = None

    def transaction_cost_rate(self) -> float:
        """Trading-plan combined cost rate (facts only; does not change semantics)."""
        commission, slippage, _ = resolve_cost_model(self)
        return float(commission) + float(slippage)


_SECTOR_FEATURE_PROVIDER_SHARED_CACHE: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()
_LOCAL_OHLCV_SHARED_CACHE: weakref.WeakKeyDictionary[Any, dict[tuple[str, str, str], pd.DataFrame]] = weakref.WeakKeyDictionary()


def _get_shared_sector_feature_provider(*, data_manager: Any) -> Any | None:
    """复用同一 data_manager 的 SectorFeatureProvider，放大其内部内存缓存收益。"""
    if data_manager is None:
        return None
    try:
        cached = _SECTOR_FEATURE_PROVIDER_SHARED_CACHE.get(data_manager)
        if cached is not None:
            return cached
    except TypeError:
        # 某些 mock/临时对象不支持 weakref，回退为按次构造，保证兼容。
        cached = None

    from zservices.sector.sector_feature_provider import SectorFeatureProvider

    provider = SectorFeatureProvider(data_manager)
    try:
        _SECTOR_FEATURE_PROVIDER_SHARED_CACHE[data_manager] = provider
    except TypeError:
        return provider
    return provider


def _get_cached_local_ohlcv(*, data_manager: Any, symbol: str, start_date: str, end_date: str) -> pd.DataFrame | None:
    if data_manager is None:
        return None
    key = (str(symbol or "").strip(), str(start_date or "").strip(), str(end_date or "").strip())
    try:
        bucket = _LOCAL_OHLCV_SHARED_CACHE.get(data_manager)
        if not isinstance(bucket, dict):
            return None
        cached = bucket.get(key)
        return cached.copy() if isinstance(cached, pd.DataFrame) and not cached.empty else None
    except TypeError:
        return None


def _set_cached_local_ohlcv(*, data_manager: Any, symbol: str, start_date: str, end_date: str, df: pd.DataFrame) -> None:
    if data_manager is None or df is None or getattr(df, "empty", True):
        return
    key = (str(symbol or "").strip(), str(start_date or "").strip(), str(end_date or "").strip())
    try:
        bucket = _LOCAL_OHLCV_SHARED_CACHE.get(data_manager)
        if not isinstance(bucket, dict):
            bucket = {}
            _LOCAL_OHLCV_SHARED_CACHE[data_manager] = bucket
        bucket[key] = df.copy()
    except TypeError:
        return


def _coerce_bool(value: object, default: bool) -> bool:
    if value is None:
        return bool(default)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off", ""}:
        return False
    return bool(default)


def _coerce_int(value: object, default: int, *, min_value: int | None = None) -> int:
    try:
        out = int(value)
    except (TypeError, ValueError, OverflowError):
        out = int(default)
    if min_value is not None:
        out = max(int(min_value), out)
    return int(out)


def _coerce_float(value: object, default: float, *, min_value: float | None = None) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        out = float(default)
    if min_value is not None:
        out = max(float(min_value), out)
    return float(out)


def _get_trading_plan_config_value(
    get_config_value: Any,
    cfg: TradingPlanGenerationConfig,
    field_name: str,
    default: Any,
) -> Any:
    return get_config_value(
        f"trading_plan_generation.{field_name}",
        getattr(cfg, field_name, default),
    )


def _get_trading_plan_float_config(
    get_config_value: Any,
    cfg: TradingPlanGenerationConfig,
    field_name: str,
    default: float,
    *,
    min_value: float | None = None,
) -> float:
    default_eff = float(getattr(cfg, field_name, default))
    return _coerce_float(
        _get_trading_plan_config_value(get_config_value, cfg, field_name, default_eff),
        default_eff,
        min_value=min_value,
    )


def _get_trading_plan_int_config(
    get_config_value: Any,
    cfg: TradingPlanGenerationConfig,
    field_name: str,
    default: int,
    *,
    min_value: int | None = None,
) -> int:
    default_eff = int(getattr(cfg, field_name, default))
    return _coerce_int(
        _get_trading_plan_config_value(get_config_value, cfg, field_name, default_eff),
        default_eff,
        min_value=min_value,
    )


def _get_trading_plan_bool_config(
    get_config_value: Any,
    cfg: TradingPlanGenerationConfig,
    field_name: str,
    default: bool,
) -> bool:
    default_eff = bool(getattr(cfg, field_name, default))
    return _coerce_bool(
        _get_trading_plan_config_value(get_config_value, cfg, field_name, default_eff),
        default_eff,
    )


def _try_build_trading_plan_generation_config_from_ssot() -> TradingPlanGenerationConfig:
    """Best-effort: read TradingPlanGenerationConfig defaults from config/config.json (SSOT).

    Rationale:
    - Keep TradingPlanGenerationConfig as a pure dataclass (no implicit IO on construction).
    - Allow ops to tune strictness (e.g., behind/short-history thresholds) via SSOT.
    - If SSOT keys are missing/invalid, fall back to dataclass defaults.
    """

    cfg = TradingPlanGenerationConfig()
    try:
        from config.unified_config_v2 import get_config_value

        # NOTE (赚钱语义优先 + 防遗忘):
        # - market_env_weight_policy_mode 若长期保持 off，很容易“永远不开启 shadow 观测”，导致功能被遗忘。
        # - 我们将 SSOT 缺省值设为 shadow：仅产出诊断/证据，不改变交易行为；apply 仍需显式开启。
        raw_me_mode = get_config_value(
            "trading_plan_generation.market_env_weight_policy_mode",
            "shadow",
        )
        me_mode = str(raw_me_mode or "").lower().strip() or "shadow"
        if me_mode not in {"off", "shadow", "apply"}:
            me_mode = "shadow"

        raw_me_path = get_config_value(
            "trading_plan_generation.market_env_weight_policy_path",
            getattr(cfg, "market_env_weight_policy_path", "runtime_data/market_env_trader_weight_policy_last.json"),
        )
        me_path = str(raw_me_path or getattr(cfg, "market_env_weight_policy_path", "") or "").strip()

        raw_me_min_samples = get_config_value(
            "trading_plan_generation.market_env_weight_policy_min_samples",
            int(getattr(cfg, "market_env_weight_policy_min_samples", 5)),
        )
        me_min_samples = max(0, int(raw_me_min_samples))

        raw_me_clip = get_config_value(
            "trading_plan_generation.market_env_weight_policy_clip",
            float(getattr(cfg, "market_env_weight_policy_clip", 0.25)),
        )
        try:
            me_clip = float(raw_me_clip)
        except (TypeError, ValueError, OverflowError):
            me_clip = float(getattr(cfg, "market_env_weight_policy_clip", 0.25))
        me_clip = float(max(0.0, min(1.0, me_clip)))

        raw_me_lag = get_config_value(
            "trading_plan_generation.market_env_weight_policy_max_window_end_lag_days",
            int(getattr(cfg, "market_env_weight_policy_max_window_end_lag_days", 21)),
        )
        me_lag = max(0, int(raw_me_lag))

        raw_trader_rl_registry_path = get_config_value(
            "trading_plan_generation.trader_rl_serving_registry_path",
            getattr(cfg, "trader_rl_serving_registry_path", "runtime_data/trader_rl_incumbent_registry.json"),
        )
        trader_rl_registry_path = (
            str(raw_trader_rl_registry_path or "").strip()
            or "runtime_data/trader_rl_incumbent_registry.json"
        )
        raw_rl_shadow_field = get_config_value(
            "trading_plan_generation.rl_serving_readonly_candidate_shadow_field",
            None,
        )
        if raw_rl_shadow_field in {None, ""}:
            raw_rl_shadow_field = get_config_value(
                "trading_plan_generation.rl_serving_selection_scores_raw_shadow_mode",
                getattr(cfg, "rl_serving_readonly_candidate_shadow_field", "off"),
            )
        rl_shadow_field = str(raw_rl_shadow_field or "").strip().lower() or "off"
        if rl_shadow_field not in {"off", "selection_scores_raw", "effective_scores", "effective_scores_rank_based", "ranked_symbols"}:
            rl_shadow_field = "off"
        raw_h3_apply_mode = get_config_value(
            "trading_plan_generation.h3_formal_apply_mode",
            getattr(cfg, "h3_formal_apply_mode", "off"),
        )
        h3_apply_mode = str(raw_h3_apply_mode or "").strip().lower() or "off"
        if h3_apply_mode not in {"off", "single_stable_signal", "stable_held_signals", "all_held_signals"}:
            h3_apply_mode = "off"

        overrides = {
            "max_position_size": _get_trading_plan_float_config(
                get_config_value,
                cfg,
                "max_position_size",
                0.1,
                min_value=0.0,
            ),
            "target_gross_exposure": _get_trading_plan_float_config(
                get_config_value,
                cfg,
                "target_gross_exposure",
                1.0,
                min_value=0.0,
            ),
            "exposure_cap": _get_trading_plan_float_config(
                get_config_value,
                cfg,
                "exposure_cap",
                0.9,
                min_value=0.0,
            ),
            "max_orders_per_trader": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "max_orders_per_trader",
                3,
                min_value=0,
            ),
            "max_orders_per_trader_cap": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "max_orders_per_trader_cap",
                15,
                min_value=0,
            ),
            "max_candidate_eval_per_trader": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "max_candidate_eval_per_trader",
                60,
                min_value=0,
            ),
            "candidate_ohlcv_lookback_days": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "candidate_ohlcv_lookback_days",
                180,
                min_value=1,
            ),
            "enable_local_market_data_preflight": _get_trading_plan_bool_config(
                get_config_value,
                cfg,
                "enable_local_market_data_preflight",
                True,
            ),
            "local_market_data_max_insufficient_history_symbols": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "local_market_data_max_insufficient_history_symbols",
                2,
                min_value=0,
            ),
            "local_market_data_max_behind_symbols": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "local_market_data_max_behind_symbols",
                2,
                min_value=0,
            ),
            "enable_offline_eval_weights": _get_trading_plan_bool_config(
                get_config_value,
                cfg,
                "enable_offline_eval_weights",
                True,
            ),
            "offline_eval_horizon": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "offline_eval_horizon",
                60,
                min_value=1,
            ),
            "offline_eval_max_staleness_trading_days": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "offline_eval_max_staleness_trading_days",
                10,
                min_value=0,
            ),
            "offline_eval_carry_forward_max_staleness_trading_days": _get_trading_plan_int_config(
                get_config_value,
                cfg,
                "offline_eval_carry_forward_max_staleness_trading_days",
                30,
                min_value=0,
            ),
            "market_env_weight_policy_mode": str(me_mode),
            "market_env_weight_policy_path": str(me_path),
            "market_env_weight_policy_min_samples": int(me_min_samples),
            "market_env_weight_policy_clip": float(me_clip),
            "market_env_weight_policy_max_window_end_lag_days": int(me_lag),
            "trader_rl_serving_registry_path": str(trader_rl_registry_path),
            "rl_serving_readonly_candidate_shadow_field": str(rl_shadow_field),
            "h3_formal_apply_mode": str(h3_apply_mode),
        }
        return replace(cfg, **overrides)
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return cfg


def build_trading_plan_generation_config_with_overrides(
    **overrides: Any,
) -> TradingPlanGenerationConfig:
    """Build config from SSOT base, then apply explicit overrides."""
    base_cfg = _try_build_trading_plan_generation_config_from_ssot()
    if not overrides:
        return base_cfg
    return replace(base_cfg, **overrides)


def _get_unified_data_manager():  # noqa: ANN001
    """Return the UnifiedDataManager via the canonical SSOT entrypoint.

    Note: call through the module attribute so tests can patch
    `zinfra.persistence.unified_data_manager.get_unified_data_manager` without
    patch drift.
    """
    from zinfra.persistence import unified_data_manager as udm

    # Plan generation must be replayable and must not trigger implicit downloads.
    return udm.get_local_unified_data_manager()


def _normalize_iso_ymd(date_str: str) -> str | None:
    """Normalize date string to YYYY-MM-DD (best-effort, local-only helper)."""
    s = str(date_str or "").strip()
    if not s:
        return None
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if len(s) >= 8 and s[:8].isdigit():
        y = s[:8]
        return f"{y[:4]}-{y[4:6]}-{y[6:8]}"
    try:
        return pd.to_datetime(s, errors="coerce").date().isoformat()
    except (TypeError, ValueError):
        return None


def _compute_auto_exclusions_for_snapshot(
    *,
    snapshot: dict[str, Any],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
) -> tuple[set[str], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_auto_exclusions as _m,
    )

    compute_auto_exclusions = _m._compute_auto_exclusions_for_snapshot
    return compute_auto_exclusions(
        snapshot=dict(snapshot or {}),
        as_of_date=str(as_of_date),
        cfg=cfg,
        data_manager=data_manager,
    )


def _select_eval_candidates(
    symbols: list[str],
    scores_by_symbol: dict[str, float],
    *,
    cap: int,
) -> list[str]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_auto_exclusions as _m,
    )

    select_eval_candidates = _m._select_eval_candidates
    return select_eval_candidates(symbols=list(symbols or []), scores_by_symbol=dict(scores_by_symbol or {}), cap=int(cap))


def _compute_auto_exclusions_for_symbol_list(
    *,
    symbols: list[str],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    context: dict[str, Any],
) -> tuple[set[str], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_auto_exclusions as _m,
    )

    compute_auto_exclusions = _m._compute_auto_exclusions_for_symbol_list
    return compute_auto_exclusions(
        symbols=list(symbols or []),
        as_of_date=str(as_of_date),
        cfg=cfg,
        data_manager=data_manager,
        context=dict(context or {}),
    )


def _redistribute_target_positions(
    *,
    weights_by_symbol: dict[str, float],
    target_exposure: float,
    max_position_size: float,
    max_iterations: int = 10,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Redistribute target exposure across symbols under a per-symbol cap (facts-only helper).

    Why:
    - The first-pass allocation uses proportional weights but clips at max_position_size.
      When some symbols hit the cap, the total exposure can fall well below target_exposure,
      leaving cash idle (core issue behind profitability gate failures).
    """
    diag: dict[str, Any] = {"facts_only": True, "status": "skipped"}

    max_pos = float(max_position_size)
    budget = float(target_exposure)
    if max_pos <= 0.0 or budget <= 0.0 or not weights_by_symbol:
        diag["reason"] = "no_budget_or_no_weights"
        return {}, diag

    # Normalize weights (non-negative only).
    weights: dict[str, float] = {}
    for sym, w in (weights_by_symbol or {}).items():
        s = str(sym or "").strip()
        if not s:
            continue
        try:
            ww = float(w or 0.0)
        except (TypeError, ValueError, OverflowError):
            ww = 0.0
        if ww > 0.0:
            weights[s] = float(ww)
    if not weights:
        diag["reason"] = "no_positive_weights"
        return {}, diag

    # Pass 1: proportional allocation with cap.
    total_w = float(sum(weights.values()))
    alloc: dict[str, float] = {}
    if total_w <= 0.0:
        diag["reason"] = "invalid_weight_sum"
        return {}, diag
    for sym in sorted(weights.keys()):
        alloc[sym] = float(min(max_pos, budget * float(weights[sym]) / total_w))

    used = float(sum(alloc.values()))
    remaining = float(budget - used)
    iterations = 0
    # Pass 2+: redistribute leftover budget among symbols that are not capped.
    while remaining > 1e-12 and iterations < int(max_iterations):
        iterations += 1
        room_syms = [s for s in sorted(weights.keys()) if float(alloc.get(s, 0.0)) < max_pos - 1e-12]
        if not room_syms:
            break
        room_wsum = float(sum(weights.get(s, 0.0) for s in room_syms))
        if room_wsum <= 0.0:
            break
        changed = False
        for sym in room_syms:
            if remaining <= 1e-12:
                break
            cur = float(alloc.get(sym, 0.0))
            room = float(max_pos - cur)
            if room <= 0.0:
                continue
            add = remaining * float(weights.get(sym, 0.0)) / room_wsum
            add = float(min(room, add))
            if add > 0.0:
                alloc[sym] = float(cur + add)
                remaining -= float(add)
                changed = True
        if not changed:
            break

    diag.update(
        {
            "status": "success",
            "target_exposure": float(budget),
            "max_position_size": float(max_pos),
            "symbol_count": int(len(alloc)),
            "total_exposure_after": float(sum(alloc.values())),
            "iterations": int(iterations),
            "remaining_unallocated": float(max(0.0, remaining)),
        }
    )
    return alloc, diag


def _try_load_paper_active_trading_policy_override() -> tuple[dict[str, Any] | None, str | None]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as _m,
    )

    load_override = _m._try_load_paper_active_trading_policy_override
    return load_override()


def _predict_trader_rl_target_rows(**kwargs: Any) -> dict[str, Any]:
    """Thin wrapper: keep RL serving prediction patch surface in this canonical module."""
    from zservices.training.rl_serving_runtime import predict_trader_rl_target_rows

    return predict_trader_rl_target_rows(**kwargs)


def _build_trader_evidence_snapshot(
    *,
    as_of_date: str,
    trader_type: str,
    plan_inputs: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    signals_list: list[dict[str, Any]],
    trading_plan: dict[str, Any] | None,
    governance: dict[str, Any] | None,
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_evidence_snapshot as _m,
    )

    build_snapshot = _m._build_trader_evidence_snapshot
    return build_snapshot(
        as_of_date=str(as_of_date),
        trader_type=str(trader_type),
        plan_inputs=dict(plan_inputs) if isinstance(plan_inputs, dict) else None,
        diagnostics=dict(diagnostics) if isinstance(diagnostics, dict) else None,
        signals_list=list(signals_list or []),
        trading_plan=dict(trading_plan) if isinstance(trading_plan, dict) else None,
        governance=dict(governance) if isinstance(governance, dict) else None,
    )


def _build_trade_gate_fact(
    *,
    as_of_date: str,
    trader_type: str,
    selected_symbols: list[str],
    signals_summary: dict[str, Any] | None,
    plan_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Emit trade gate facts (gate_v0 default; no behavior change)."""
    try:
        from zservices.trading.trade_gate_service import TradeGateService

        gate = TradeGateService(gate_version_id="gate_v0")
        return gate.decide(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type),
            selected_symbols=[str(s) for s in (selected_symbols or []) if str(s)],
            signals_summary=dict(signals_summary) if isinstance(signals_summary, dict) else None,
            plan_summary=dict(plan_summary) if isinstance(plan_summary, dict) else None,
        )
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return None


def _build_signals_from_candidates(
    *,
    symbols_for_orders: list[str],
    scores_by_symbol: dict[str, float],
    cfg: TradingPlanGenerationConfig,
) -> dict[str, dict[str, Any]]:
    symbols = dedup_keep_order([str(s) for s in symbols_for_orders if str(s)])
    if not symbols:
        return {}

    target = float(cfg.target_gross_exposure)
    max_pos = float(cfg.max_position_size)

    # Phase B: use StockSelector scores (if available) to allocate exposure.
    # Long-only: negative scores are treated as 0.0.
    raw_weights: list[float] = []
    for sym in symbols:
        try:
            raw_weights.append(max(0.0, float(scores_by_symbol.get(sym, 0.0))))
        except (TypeError, ValueError, OverflowError):
            raw_weights.append(0.0)

    total_w = float(sum(raw_weights))
    if total_w <= 0.0:
        # Do NOT fallback to "candidate => equal-weight orders" on missing/invalid scores.
        return {}

    out: dict[str, dict[str, Any]] = {}
    for sym, w in zip(symbols, raw_weights, strict=False):
        weight = float(w) / total_w if total_w > 0 else 0.0
        pos = min(max_pos, target * weight)
        out[sym] = {
            "target_position": float(pos),
            "signal_strength": float(weight),
            "confidence": float(min(1.0, max(0.0, weight))),
            "score": float(scores_by_symbol.get(sym, 0.0) or 0.0),
        }
    return out


def with_plan_input_seat_state_snapshot(
    *,
    plan_inputs: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Any,
) -> dict[str, Any] | None:
    """Thin wrapper: keep plan-input seat snapshot helper on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as _m,
    )

    return _m.with_plan_input_seat_state_snapshot(
        plan_inputs=plan_inputs,
        as_of_date=str(as_of_date),
        trader_type=trader_type,
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )


def build_order_builder_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Any,
) -> dict[str, Any] | None:
    """Thin wrapper: keep order-builder seat snapshot helper on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as _m,
    )

    build_snapshot = _m._build_order_builder_seat_state_snapshot
    return build_snapshot(
        plan_inputs_payload=plan_inputs_payload,
        as_of_date=str(as_of_date),
        trader_type=trader_type,
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )


def _load_trader_weights_from_offline_eval(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    market_env_trader_suggestions: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
        _load_trader_weights_from_offline_eval as _impl,
    )

    return _impl(
        cfg=cfg,
        trader_types=trader_types,
        as_of_date=as_of_date,
        market_env_trader_suggestions=market_env_trader_suggestions,
    )


def _try_carry_forward_last_weights(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    out_diag: dict[str, Any],
    last: dict[str, Any] | None,
    weights_last_path: Path,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
        _try_carry_forward_last_weights as _impl,
    )

    return _impl(
        cfg=cfg,
        trader_types=trader_types,
        as_of_date=as_of_date,
        out_diag=out_diag,
        last=last,
        weights_last_path=weights_last_path,
    )


def _try_attach_sector_features_best_effort(
    *,
    data_manager: Any,
    symbol: str,
    end_date: str,
    df: Any,
) -> Any:
    if df is None or getattr(df, "empty", True):
        return df
    try:
        current_required_cols = (
            "sector_pct_change",
            "sector_turnover_rate",
            "sector_count",
            "industry_net_amount",
            "industry_flow_balance_ratio",
            "industry_net_amount_per_company",
            "concept_net_amount",
            "concept_flow_balance_ratio",
        )
        legacy_required_cols = (
            "sector_pct_change",
            "sector_turnover_rate",
            "sector_count",
            "industry_net_amount",
            "industry_net_amount_rate",
            "concept_net_amount",
            "concept_net_amount_rate",
        )
        raw_columns = getattr(df, "columns", None)
        columns = tuple(raw_columns) if raw_columns is not None else tuple()
        if all(col in columns for col in current_required_cols) or all(col in columns for col in legacy_required_cols):
            return df

        base_df = df
        overlapping = [col for col in (*current_required_cols, *legacy_required_cols) if col in columns]
        if overlapping:
            base_df = df.drop(columns=overlapping, errors="ignore")
        provider = _get_shared_sector_feature_provider(data_manager=data_manager)
        if provider is None:
            return df
        enriched = provider.attach_sector_features_to_stock_df(
            stock_df=base_df,
            con_code=str(symbol),
            member_date=str(end_date),
        )
        if enriched is not None and not getattr(enriched, "empty", True):
            return enriched
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return df
    return df


def _try_attach_cyq_features_best_effort(
    *,
    data_manager: Any,
    symbol: str,
    df: Any,
) -> Any:
    if df is None or getattr(df, "empty", True):
        return df
    try:
        required_cols = (
            "cyq_winner_rate",
            "cyq_cost_50pct",
            "cyq_cost_band_width",
            "cyq_price_to_cost50",
        )
        raw_columns = getattr(df, "columns", None)
        columns = tuple(raw_columns) if raw_columns is not None else tuple()
        if all(col in columns for col in required_cols):
            return df

        from zservices.providers.cyq_feature_provider import CyqFeatureProvider

        base_df = df
        overlapping = [col for col in required_cols if col in columns]
        if overlapping:
            base_df = df.drop(columns=overlapping, errors="ignore")
        provider = CyqFeatureProvider(data_manager)
        enriched = provider.attach_cyq_features_to_stock_df(
            stock_df=base_df,
            symbol=str(symbol),
        )
        if enriched is not None and not getattr(enriched, "empty", True):
            return enriched
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return df
    return df


def _try_load_local_ohlcv(
    *,
    data_manager: Any,
    symbol: str,
    start_date: str,
    end_date: str,
) -> Any | None:
    try:
        cached = _get_cached_local_ohlcv(
            data_manager=data_manager,
            symbol=str(symbol),
            start_date=str(start_date),
            end_date=str(end_date),
        )
        if cached is not None and not cached.empty:
            return cached
        df = data_manager.get_stock_data(
            str(symbol),
            start_date=str(start_date),
            end_date=str(end_date),
            with_indicators=False,
        )
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return None
    if df is None or getattr(df, "empty", True):
        return None
    df = _try_attach_sector_features_best_effort(
        data_manager=data_manager,
        symbol=str(symbol),
        end_date=str(end_date),
        df=df,
    )
    df = _try_attach_cyq_features_best_effort(
        data_manager=data_manager,
        symbol=str(symbol),
        df=df,
    )
    if df is not None and not getattr(df, "empty", True):
        _set_cached_local_ohlcv(
            data_manager=data_manager,
            symbol=str(symbol),
            start_date=str(start_date),
            end_date=str(end_date),
            df=df,
        )
    return df


def _try_get_last_close_price(
    *,
    data_manager: Any | None,
    symbol: str,
    as_of_date: str,
    lookback_days: int = 30,
) -> float | None:
    """Best-effort last close price for a symbol at/within lookback window.

    Contract:
    - local SSOT only (UnifiedDataManager)
    - deterministic
    """
    if data_manager is None:
        return None
    try:
        start_date = date_minus_days(str(as_of_date), days=int(lookback_days))
        df = _try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(symbol),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        if df is None or getattr(df, "empty", True):
            return None
        if "close" in df.columns:
            try:
                v = df["close"].iloc[-1]
                p = float(v)
                return p if p > 0 else None
            except (TypeError, ValueError, OverflowError):
                return None
    except (TypeError, ValueError):
        return None
    return None


def _build_portfolio_snapshot(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    account_config: Any | None,
) -> tuple[dict[str, Any], dict[str, float], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_portfolio_snapshot as _m,
    )

    build_snapshot = _m._build_portfolio_snapshot
    return build_snapshot(cfg=cfg, as_of_date=str(as_of_date), account_config=account_config)


def _build_executable_orders_from_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    portfolio: dict[str, Any],
    shares_by_symbol: dict[str, float],
    signals: dict[str, dict[str, Any]],
    seat_state_snapshot: dict[str, Any] | None = None,
    risk_hard_limits: dict[str, Any] | None = None,
    enable_rebalance: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_order_builder import (
        _build_executable_orders_from_signals as _impl,
    )

    return _impl(
        as_of_date=as_of_date,
        cfg=cfg,
        portfolio=portfolio,
        shares_by_symbol=shares_by_symbol,
        signals=signals,
        seat_state_snapshot=seat_state_snapshot,
        risk_hard_limits=risk_hard_limits,
        enable_rebalance=enable_rebalance,
    )


def _build_executable_orders_summary(diag: dict[str, Any]) -> dict[str, Any]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from .trading_plan_generation_service_modules.trading_plan_generation_service_order_builder import (
        _build_executable_orders_summary as _impl,
    )

    return _impl(diag=dict(diag or {}))


def _as_yyyymmdd(dt: object) -> str | None:
    try:
        if dt is None:
            return None
        if isinstance(dt, str):
            # Accept YYYY-MM-DD or YYYYMMDD; normalize to YYYYMMDD when possible.
            s = dt.strip()
            if len(s) == 10 and s[4] == "-" and s[7] == "-":
                return datetime.strptime(s, "%Y-%m-%d").strftime("%Y%m%d")
            if len(s) == 8 and s.isdigit():
                return s
            return None
        if hasattr(dt, "strftime"):
            return dt.strftime("%Y%m%d")
    except (TypeError, ValueError):
        return None
    return None


def _try_extract_df_max_date_yyyymmdd(df: object) -> str | None:
    try:
        if df is None or getattr(df, "empty", True):
            return None
        idx = getattr(df, "index", None)
        if idx is not None and hasattr(idx, "max"):
            mx = idx.max()
            return _as_yyyymmdd(mx)
        # Fallback to common date columns
        for col in ("date", "trade_date"):
            if hasattr(df, "__contains__") and col in df:
                s = df[col]
                if hasattr(s, "max"):
                    return _as_yyyymmdd(s.max())
    except (TypeError, ValueError, AttributeError, KeyError, IndexError):
        return None
    return None


def _compute_local_ohlcv_freshness(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
) -> dict[str, Any]:
    """Compute observable local OHLCV freshness evidence (local SSOT only)."""
    out: dict[str, Any] = {
        "as_of_date": str(as_of_date),
        "lookback_days": int(lookback_days),
        "symbol_count": int(len(symbols)),
    }
    if data_manager is None:
        out["status"] = "skipped"
        out["reason"] = "data_manager_missing"
        return out

    syms = dedup_keep_order([str(s) for s in (symbols or []) if str(s)])
    if not syms:
        out["status"] = "skipped"
        out["reason"] = "no_symbols"
        return out

    start_date = date_minus_days(str(as_of_date), days=int(lookback_days))
    out["start_date"] = str(start_date)

    max_dates: dict[str, str] = {}
    missing: list[str] = []
    for sym in syms:
        df = _try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(sym),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        mx = _try_extract_df_max_date_yyyymmdd(df)
        if mx is None:
            missing.append(str(sym))
        else:
            max_dates[str(sym)] = str(mx)

    out["status"] = "success"
    out["max_date_by_symbol"] = dict(max_dates)
    out["missing_symbols"] = list(missing)
    out["missing_count"] = int(len(missing))

    try:
        out["max_date_global"] = max(max_dates.values()) if max_dates else None
    except ValueError:
        out["max_date_global"] = None
    return out


def _estimate_trading_days_per_year(*, as_of_date: str) -> tuple[int | None, dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_volatility_evidence as _m,
    )

    estimate_days = _m._estimate_trading_days_per_year
    return estimate_days(as_of_date=str(as_of_date))


def _compute_local_volatility_evidence(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
    min_return_obs: int = 20,
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_volatility_evidence as _m,
    )

    compute_evidence = _m._compute_local_volatility_evidence
    return compute_evidence(
        data_manager=data_manager,
        symbols=list(symbols or []),
        as_of_date=str(as_of_date),
        lookback_days=int(lookback_days),
        min_return_obs=int(min_return_obs),
    )


def _apply_inverse_vol_governance_to_signals(
    *,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any],
    cfg: TradingPlanGenerationConfig,
    cap: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_inverse_vol_governance as _m,
    )

    apply_governance = _m._apply_inverse_vol_governance_to_signals
    return apply_governance(
        signals=dict(signals or {}),
        vol_evidence=dict(vol_evidence or {}),
        cfg=cfg,
        cap=float(cap),
    )


def _apply_position_sizing_to_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any] | None,
    mode_requested: str,
    apply_mode_requested: str,
    calibration_evidence: dict[str, Any] | None = None,
    posterior_evidence: dict[str, Any] | None = None,
    mode_policy_evidence: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/.

    Purpose:
    - Phase 0: introduce a deterministic, replayable position cap layer (kelly_cap_only).
    - Output facts-only diagnostics and support shadow/enforce application modes.
    """
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_position_sizing as _m,
    )

    apply_position_sizing = _m._apply_position_sizing_to_signals
    return apply_position_sizing(
        as_of_date=str(as_of_date),
        cfg=cfg,
        signals=dict(signals or {}),
        vol_evidence=dict(vol_evidence) if isinstance(vol_evidence, dict) else None,
        mode_requested=str(mode_requested or "off"),
        apply_mode_requested=str(apply_mode_requested or "shadow"),
        calibration_evidence=dict(calibration_evidence) if isinstance(calibration_evidence, dict) else None,
        posterior_evidence=dict(posterior_evidence) if isinstance(posterior_evidence, dict) else None,
        mode_policy_evidence=dict(mode_policy_evidence) if isinstance(mode_policy_evidence, dict) else None,
    )


def _try_get_market_env_evidence(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as _m,
    )

    get_evidence = _m._try_get_market_env_evidence
    return get_evidence(as_of_date=str(as_of_date), index_symbol=str(index_symbol), lookback_days=int(lookback_days))


def _load_active_market_env_daily_fact(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Thin wrapper: keep MarketEnv daily facts patch surface in this canonical module."""
    from zservices.market_env.daily_facts_runtime import load_active_market_env_daily_fact

    return load_active_market_env_daily_fact(
        as_of_date=str(as_of_date),
        index_symbol=str(index_symbol),
        lookback_days=int(lookback_days),
    )


def _suggest_cap_factor_from_market_env_evidence(evidence: dict[str, Any] | None) -> float:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as _m,
    )

    suggest_cap_factor = _m._suggest_cap_factor_from_market_env_evidence
    return suggest_cap_factor(evidence=dict(evidence or {}) if evidence is not None else None)


def _merge_cap_factor(*, base: float, extra: float) -> float:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as _m,
    )

    merge_cap_factor = _m._merge_cap_factor
    return merge_cap_factor(base=float(base), extra=float(extra))


def _compute_effective_generation_config_for_day(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    market_env_evidence: dict[str, Any] | None,
    market_env_cap_factor: float,
    policy_config_override: dict[str, Any] | None,
    policy_config_override_source: str | None,
) -> tuple[TradingPlanGenerationConfig, dict[str, Any]]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as _m,
    )

    compute_config = _m._compute_effective_generation_config_for_day
    return compute_config(
        cfg=cfg,
        as_of_date=str(as_of_date),
        market_env_evidence=dict(market_env_evidence or {}) if market_env_evidence is not None else None,
        market_env_cap_factor=float(market_env_cap_factor),
        policy_config_override=dict(policy_config_override) if isinstance(policy_config_override, dict) else None,
        policy_config_override_source=str(policy_config_override_source or ""),
    )


def _derive_market_env_trader_suggestions_from_evidence(
    *,
    as_of_date: str,
    evidence: dict[str, Any] | None,
    traders: list[str],
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as _m,
    )

    derive_suggestions = _m._derive_market_env_trader_suggestions_from_evidence
    return derive_suggestions(
        as_of_date=str(as_of_date),
        evidence=dict(evidence or {}) if evidence is not None else None,
        traders=list(traders or []),
    )


def _build_trader_signals_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    history_cache: dict[str, Any],
    plan_inputs: dict[str, Any] | None = None,
    account_config: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot import (
        _build_trader_signals_from_stock_selection_snapshot as _impl,
    )

    return _impl(
        snapshot=snapshot,
        trader_type=trader_type,
        as_of_date=as_of_date,
        cfg=cfg,
        data_manager=data_manager,
        history_cache=history_cache,
        plan_inputs=plan_inputs,
        account_config=account_config,
    )


def _compute_team_signal_homogeneity(
    *,
    per_trader_signals: dict[str, dict[str, dict[str, Any]]],
    ranked: list[tuple[str, float, int, float]],
    chosen: list[str],
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_diagnostics as _m,
    )

    compute_homogeneity = _m._compute_team_signal_homogeneity
    return compute_homogeneity(per_trader_signals=dict(per_trader_signals or {}), ranked=list(ranked or []), chosen=list(chosen or []))



def _compute_team_contribution_summary(
    *,
    contribs: dict[str, list[tuple[str, float, float]]],
    chosen: list[str],
    weights_by_trader: dict[str, float],
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_diagnostics as _m,
    )

    compute_summary = _m._compute_team_contribution_summary
    return compute_summary(contribs=dict(contribs or {}), chosen=list(chosen or []), weights_by_trader=dict(weights_by_trader or {}))


def _build_team_signals_from_trader_models(
    snapshot: dict[str, Any],
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    market_env_trader_suggestions: dict[str, Any] | None = None,
    plan_inputs: dict[str, Any] | None = None,
    account_config: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Phase B3-2: team plan = trader signals -> arbitration weights -> fused signals."""
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as _m,
    )

    build_team_signals = _m._build_team_signals_from_trader_models
    return build_team_signals(
        snapshot=dict(snapshot or {}),
        as_of_date=str(as_of_date),
        cfg=cfg,
        market_env_trader_suggestions=(dict(market_env_trader_suggestions) if isinstance(market_env_trader_suggestions, dict) else None),
        plan_inputs=(dict(plan_inputs) if isinstance(plan_inputs, dict) else None),
        account_config=(dict(account_config) if isinstance(account_config, dict) else None),
    )


def _load_team_offline_eval_verify_summary(
    *,
    cfg: TradingPlanGenerationConfig,
    per_trader_diag: dict[str, Any],
) -> dict[str, Any]:
    """Thin wrapper: keep production callers on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as _m,
    )

    load_summary = _m._load_team_offline_eval_verify_summary
    return load_summary(
        cfg=cfg,
        per_trader_diag=dict(per_trader_diag or {}),
    )


def _load_team_promotion_verify_summary() -> dict[str, Any]:
    """Thin wrapper: keep production callers on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as _m,
    )

    load_summary = _m._load_team_promotion_verify_summary
    return load_summary()


def _extract_candidate_symbols_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
) -> list[str]:
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict):
        return []

    if trader_type == "default":
        merged: list[str] = []
        for payload in by_trader.values():
            if not isinstance(payload, dict):
                continue
            syms = payload.get("selected_symbols") or []
            if isinstance(syms, list) and syms:
                merged.extend([str(s) for s in syms if str(s)])
        return dedup_keep_order(merged)

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, dict):
        return []
    syms = payload.get("selected_symbols") or []
    if not isinstance(syms, list):
        return []
    return [str(s) for s in syms if str(s)]


def _extract_scores_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
) -> dict[str, float]:
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict):
        return {}

    def _scores_from_payload(payload: dict[str, Any]) -> dict[str, float]:
        """Extract {symbol: score} from the v2 snapshot schema only.

        Contract (v2):
        - selected_symbols: list[str]
        - scores: list[float] aligned by index with selected_symbols

        Legacy schemas must be migrated via tools/migrate_stock_selection_snapshots_to_v2.py.
        """
        scores_obj = payload.get("scores")
        syms_obj = payload.get("selected_symbols") or []
        if not isinstance(syms_obj, list) or not isinstance(scores_obj, list):
            return {}
        if scores_obj and isinstance(scores_obj[0], dict):
            # Legacy schema must be migrated; do not parse it here (avoid backward compat).
            return {}
        out: dict[str, float] = {}
        for sym, score in zip(syms_obj, scores_obj, strict=False):
            try:
                s = str(sym)
                if not s:
                    continue
                out[s] = float(score)
            except (TypeError, ValueError, OverflowError):
                continue
        return out

    if trader_type == "default":
        # Merge scores across traders by taking the max score per symbol.
        merged: dict[str, float] = {}
        for payload in by_trader.values():
            if not isinstance(payload, dict):
                continue
            scores_map = _scores_from_payload(payload)
            for sym, sc in scores_map.items():
                prev = merged.get(sym)
                merged[sym] = float(sc) if prev is None else max(float(prev), float(sc))
        return merged

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, dict):
        return {}

    return _scores_from_payload(payload)


def _resolve_candidate_pool_for_trader(
    payload: dict[str, Any],
    *,
    trader_type: str,
) -> tuple[list[str], dict[str, float]]:
    snapshot_path = extract_stock_selection_snapshot_path(payload)
    snapshot = try_load_json(snapshot_path)
    if snapshot is None:
        return [], {}

    return (
        _extract_candidate_symbols_from_stock_selection_snapshot(
            snapshot,
            trader_type=trader_type,
        ),
        _extract_scores_from_stock_selection_snapshot(
            snapshot,
            trader_type=trader_type,
        ),
    )


def _rank_and_cap_symbols_for_orders(
    symbols: list[str],
    scores_by_symbol: dict[str, float],
    *,
    max_orders: int,
) -> list[str]:
    if not symbols:
        return []
    cap = int(max(0, max_orders))
    if cap <= 0:
        return []
    if not scores_by_symbol:
        return symbols[:cap]

    scored: list[tuple[str, float]] = []
    for sym in symbols:
        try:
            scored.append((sym, float(scores_by_symbol.get(sym, 0.0))))
        except (TypeError, ValueError, OverflowError):
            scored.append((sym, 0.0))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [sym for sym, _ in scored[:cap]]


def try_build_trading_plan_generation_config_from_ssot() -> TradingPlanGenerationConfig:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _try_build_trading_plan_generation_config_from_ssot()


def get_unified_data_manager():  # noqa: ANN001
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _get_unified_data_manager()


def normalize_iso_ymd(date_str: str) -> str | None:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _normalize_iso_ymd(date_str)


def select_eval_candidates(
    symbols: list[str],
    scores_by_symbol: dict[str, float],
    *,
    cap: int,
) -> list[str]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _select_eval_candidates(symbols, scores_by_symbol, cap=cap)


def redistribute_target_positions(
    *,
    weights_by_symbol: dict[str, float],
    target_exposure: float,
    max_position_size: float,
    max_iterations: int = 10,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _redistribute_target_positions(
        weights_by_symbol=weights_by_symbol,
        target_exposure=target_exposure,
        max_position_size=max_position_size,
        max_iterations=max_iterations,
    )


def predict_trader_rl_target_rows(**kwargs: Any) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _predict_trader_rl_target_rows(**kwargs)


def load_trader_weights_from_offline_eval(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    market_env_trader_suggestions: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=trader_types,
        as_of_date=as_of_date,
        market_env_trader_suggestions=market_env_trader_suggestions,
    )


def load_team_offline_eval_verify_summary(
    *,
    cfg: TradingPlanGenerationConfig,
    per_trader_diag: dict[str, Any],
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _load_team_offline_eval_verify_summary(cfg=cfg, per_trader_diag=per_trader_diag)


def load_team_promotion_verify_summary() -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _load_team_promotion_verify_summary()


def try_load_local_ohlcv(
    *,
    data_manager: Any,
    symbol: str,
    start_date: str,
    end_date: str,
) -> Any | None:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _try_load_local_ohlcv(
        data_manager=data_manager,
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
    )


def try_get_last_close_price(
    *,
    data_manager: Any | None,
    symbol: str,
    as_of_date: str,
    lookback_days: int = 30,
) -> float | None:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    if int(lookback_days) == 30:
        return _try_get_last_close_price(
            data_manager=data_manager,
            symbol=symbol,
            as_of_date=as_of_date,
        )
    return _try_get_last_close_price(
        data_manager=data_manager,
        symbol=symbol,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
    )


def build_executable_orders_summary(diag: dict[str, Any]) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_executable_orders_summary(diag)


def build_portfolio_snapshot(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    account_config: Any | None,
) -> tuple[dict[str, Any], dict[str, float], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_portfolio_snapshot(cfg=cfg, as_of_date=as_of_date, account_config=account_config)


def build_executable_orders_from_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    portfolio: dict[str, Any],
    shares_by_symbol: dict[str, float],
    signals: dict[str, dict[str, Any]],
    seat_state_snapshot: dict[str, Any] | None = None,
    risk_hard_limits: dict[str, Any] | None = None,
    enable_rebalance: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_executable_orders_from_signals(
        as_of_date=as_of_date,
        cfg=cfg,
        portfolio=portfolio,
        shares_by_symbol=shares_by_symbol,
        signals=signals,
        seat_state_snapshot=seat_state_snapshot,
        risk_hard_limits=risk_hard_limits,
        enable_rebalance=enable_rebalance,
    )


def try_extract_df_max_date_yyyymmdd(df: object) -> str | None:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _try_extract_df_max_date_yyyymmdd(df)


def estimate_trading_days_per_year(*, as_of_date: str) -> tuple[int | None, dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _estimate_trading_days_per_year(as_of_date=as_of_date)


def load_active_market_env_daily_fact(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _load_active_market_env_daily_fact(
        as_of_date=as_of_date,
        index_symbol=index_symbol,
        lookback_days=lookback_days,
    )


def try_get_market_env_evidence(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _try_get_market_env_evidence(
        as_of_date=as_of_date,
        index_symbol=index_symbol,
        lookback_days=lookback_days,
    )


def suggest_cap_factor_from_market_env_evidence(evidence: dict[str, Any] | None) -> float:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _suggest_cap_factor_from_market_env_evidence(evidence)


def merge_cap_factor(*, base: float, extra: float) -> float:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _merge_cap_factor(base=base, extra=extra)


def compute_effective_generation_config_for_day(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    market_env_evidence: dict[str, Any] | None,
    market_env_cap_factor: float,
    policy_config_override: dict[str, Any] | None,
    policy_config_override_source: str | None,
) -> tuple[TradingPlanGenerationConfig, dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date=as_of_date,
        market_env_evidence=market_env_evidence,
        market_env_cap_factor=market_env_cap_factor,
        policy_config_override=policy_config_override,
        policy_config_override_source=policy_config_override_source,
    )


def derive_market_env_trader_suggestions_from_evidence(
    *,
    as_of_date: str,
    evidence: dict[str, Any] | None,
    traders: list[str],
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _derive_market_env_trader_suggestions_from_evidence(
        as_of_date=as_of_date,
        evidence=evidence,
        traders=traders,
    )


def compute_local_ohlcv_freshness(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_local_ohlcv_freshness(
        data_manager=data_manager,
        symbols=symbols,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
    )


def compute_local_volatility_evidence(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
    min_return_obs: int = 20,
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_local_volatility_evidence(
        data_manager=data_manager,
        symbols=symbols,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        min_return_obs=min_return_obs,
    )


def try_load_paper_active_trading_policy_override() -> tuple[dict[str, Any] | None, str | None]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _try_load_paper_active_trading_policy_override()


def compute_auto_exclusions_for_snapshot(
    *,
    snapshot: dict[str, Any],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
) -> tuple[set[str], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_auto_exclusions_for_snapshot(
        snapshot=snapshot,
        as_of_date=as_of_date,
        cfg=cfg,
        data_manager=data_manager,
    )


def apply_inverse_vol_governance_to_signals(
    *,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any],
    cfg: TradingPlanGenerationConfig,
    cap: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _apply_inverse_vol_governance_to_signals(
        signals=signals,
        vol_evidence=vol_evidence,
        cfg=cfg,
        cap=cap,
    )


def apply_position_sizing_to_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any] | None,
    mode_requested: str,
    apply_mode_requested: str,
    calibration_evidence: dict[str, Any] | None = None,
    posterior_evidence: dict[str, Any] | None = None,
    mode_policy_evidence: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _apply_position_sizing_to_signals(
        as_of_date=as_of_date,
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested=mode_requested,
        apply_mode_requested=apply_mode_requested,
        calibration_evidence=calibration_evidence,
        posterior_evidence=posterior_evidence,
        mode_policy_evidence=mode_policy_evidence,
    )


def build_trade_gate_fact(
    *,
    as_of_date: str,
    trader_type: str,
    selected_symbols: list[str],
    signals_summary: dict[str, Any] | None,
    plan_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_trade_gate_fact(
        as_of_date=as_of_date,
        trader_type=trader_type,
        selected_symbols=selected_symbols,
        signals_summary=signals_summary,
        plan_summary=plan_summary,
    )


def build_trader_evidence_snapshot(
    *,
    as_of_date: str,
    trader_type: str,
    plan_inputs: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    signals_list: list[dict[str, Any]],
    trading_plan: dict[str, Any] | None,
    governance: dict[str, Any] | None,
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_trader_evidence_snapshot(
        as_of_date=as_of_date,
        trader_type=trader_type,
        plan_inputs=plan_inputs,
        diagnostics=diagnostics,
        signals_list=signals_list,
        trading_plan=trading_plan,
        governance=governance,
    )


def build_trader_signals_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    history_cache: dict[str, Any],
    plan_inputs: dict[str, Any] | None = None,
    account_config: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_trader_signals_from_stock_selection_snapshot(
        snapshot,
        trader_type=trader_type,
        as_of_date=as_of_date,
        cfg=cfg,
        data_manager=data_manager,
        history_cache=history_cache,
        plan_inputs=plan_inputs,
        account_config=account_config,
    )


def build_team_signals_from_trader_models(
    snapshot: dict[str, Any],
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    market_env_trader_suggestions: dict[str, Any] | None = None,
    plan_inputs: dict[str, Any] | None = None,
    account_config: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_team_signals_from_trader_models(
        snapshot,
        as_of_date=as_of_date,
        cfg=cfg,
        market_env_trader_suggestions=market_env_trader_suggestions,
        plan_inputs=plan_inputs,
        account_config=account_config,
    )


def compute_team_signal_homogeneity(
    *,
    per_trader_signals: dict[str, dict[str, dict[str, Any]]],
    ranked: list[tuple[str, float, int, float]],
    chosen: list[str],
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_team_signal_homogeneity(
        per_trader_signals=per_trader_signals,
        ranked=ranked,
        chosen=chosen,
    )


def compute_team_contribution_summary(
    *,
    contribs: dict[str, list[tuple[str, float, float]]],
    chosen: list[str],
    weights_by_trader: dict[str, float],
) -> dict[str, Any]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_team_contribution_summary(
        contribs=contribs,
        chosen=chosen,
        weights_by_trader=weights_by_trader,
    )


def extract_candidate_symbols_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
) -> list[str]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _extract_candidate_symbols_from_stock_selection_snapshot(snapshot, trader_type=trader_type)


def extract_scores_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
) -> dict[str, float]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _extract_scores_from_stock_selection_snapshot(snapshot, trader_type=trader_type)


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: Any | None,
    output_dir: str,
    plan_inputs: dict[str, Any] | None,
    config: TradingPlanGenerationConfig | None = None,
    prefer_governed_output: bool = False,
    policy_config_override: dict[str, Any] | None = None,
    policy_config_override_source: str | None = None,
) -> None:
    """生成/更新指定日期的交易计划文件。

    说明:
    - 保持该函数在 canonical 模块内的 import surface（tests monkeypatch 依赖）。
    - 真实实现下沉到 trading_plan_generation_service_modules/trading_plan_generation_service_generate.py。
    """
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as _m,
    )

    return _m.generate_trading_plan_for_date(
        as_of_date=str(as_of_date),
        trader_types=list(trader_types) if isinstance(trader_types, list) else None,
        account_config=account_config,
        output_dir=str(output_dir),
        plan_inputs=dict(plan_inputs) if isinstance(plan_inputs, dict) else None,
        config=config,
        prefer_governed_output=bool(prefer_governed_output),
        policy_config_override=dict(policy_config_override) if isinstance(policy_config_override, dict) else None,
        policy_config_override_source=str(policy_config_override_source or "") if policy_config_override is not None else None,
    )


class TeamDecisionCoordinator:
    """Team decision coordinator (canonical, Phase B/B3).

    Notes:
    - Primary path (B3-2): derive per-trader signals from local OHLCV, then fuse with evidence-driven weights.
    - Fail-fast: if local market data is missing and no trader signals can be derived,
      return `no_trader_signals` (do not synthesize tradable-looking signals from scores).
    - It MUST NOT read any remote data sources and must remain deterministic for replay/verification.
    """

    def __init__(self, *, cfg: TradingPlanGenerationConfig) -> None:
        self._cfg = cfg

    def build_team_signals(
        self,
        snapshot: dict[str, Any],
        *,
        as_of_date: str,
        market_env_trader_suggestions: dict[str, Any] | None = None,
        plan_inputs: dict[str, Any] | None = None,
        account_config: dict[str, Any] | None = None,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        return _build_team_signals_from_trader_models(
            snapshot,
            as_of_date=str(as_of_date),
            cfg=self._cfg,
            market_env_trader_suggestions=market_env_trader_suggestions,
            plan_inputs=plan_inputs,
            account_config=account_config,
        )


def build_default_trading_plan_generation_runtime() -> TradingPlanGenerationRuntime:
    """按当前 facade 绑定构造默认 runtime，保留现有 monkeypatch 兼容性。"""
    return TradingPlanGenerationRuntime(
        config_cls=TradingPlanGenerationConfig,
        coordinator_cls=TeamDecisionCoordinator,
        apply_inverse_vol_governance=apply_inverse_vol_governance_to_signals,
        apply_position_sizing=apply_position_sizing_to_signals,
        build_executable_orders=build_executable_orders_from_signals,
        build_executable_orders_summary=build_executable_orders_summary,
        build_portfolio_snapshot=build_portfolio_snapshot,
        build_trade_gate_fact=build_trade_gate_fact,
        build_trader_evidence_snapshot=build_trader_evidence_snapshot,
        build_trader_signals_from_stock_selection_snapshot=build_trader_signals_from_stock_selection_snapshot,
        compute_auto_exclusions_for_snapshot=compute_auto_exclusions_for_snapshot,
        compute_effective_generation_config_for_day=compute_effective_generation_config_for_day,
        compute_local_ohlcv_freshness=compute_local_ohlcv_freshness,
        compute_local_volatility_evidence=compute_local_volatility_evidence,
        derive_market_env_trader_suggestions_from_evidence=derive_market_env_trader_suggestions_from_evidence,
        extract_candidate_symbols_from_stock_selection_snapshot=extract_candidate_symbols_from_stock_selection_snapshot,
        get_unified_data_manager=get_unified_data_manager,
        merge_cap_factor=merge_cap_factor,
        suggest_cap_factor_from_market_env_evidence=suggest_cap_factor_from_market_env_evidence,
        try_build_trading_plan_generation_config_from_ssot=try_build_trading_plan_generation_config_from_ssot,
        try_get_market_env_evidence=try_get_market_env_evidence,
        try_load_local_ohlcv=try_load_local_ohlcv,
        try_load_paper_active_trading_policy_override=try_load_paper_active_trading_policy_override,
    )


__all__ = [
    "TradingPlanGenerationConfig",
    "TradingPlanGenerationRuntime",
    "apply_inverse_vol_governance_to_signals",
    "apply_position_sizing_to_signals",
    "attach_contract_validation",
    "attach_snapshot_universe_exclusions_to_plan_diagnostics",
    "build_cost_model_snapshot",
    "build_trading_plan_generation_config_with_overrides",
    "build_default_trading_plan_generation_runtime",
    "build_executable_orders_from_signals",
    "build_executable_orders_summary",
    "build_plan_summary",
    "build_portfolio_snapshot",
    "build_signals_summary",
    "build_team_signals_from_trader_models",
    "build_trade_gate_fact",
    "build_trader_evidence_snapshot",
    "build_trader_signals_from_stock_selection_snapshot",
    "compute_auto_exclusions_for_snapshot",
    "compute_effective_generation_config_for_day",
    "compute_local_ohlcv_freshness",
    "compute_local_volatility_evidence",
    "compute_team_contribution_summary",
    "compute_team_signal_homogeneity",
    "date_minus_days",
    "dedup_keep_order",
    "derive_market_env_trader_suggestions_from_evidence",
    "ensure_dir",
    "estimate_trading_days_per_year",
    "extract_candidate_symbols_from_stock_selection_snapshot",
    "extract_excluded_symbols_from_plan_inputs_payload",
    "extract_scores_from_stock_selection_snapshot",
    "extract_stock_selection_snapshot_path",
    "filter_stock_selection_snapshot_excluding_symbols",
    "generate_trading_plan_for_date",
    "get_unified_data_manager",
    "governed_plan_path_for",
    "held_add_experiment_plan_path_for",
    "load_active_market_env_daily_fact",
    "load_team_offline_eval_verify_summary",
    "load_team_promotion_verify_summary",
    "load_trader_weights_from_offline_eval",
    "merge_cap_factor",
    "normalize_iso_ymd",
    "plan_path_for",
    "predict_trader_rl_target_rows",
    "redistribute_target_positions",
    "resolve_cost_model",
    "select_eval_candidates",
    "suggest_cap_factor_from_market_env_evidence",
    "to_jsonable",
    "try_build_trading_plan_generation_config_from_ssot",
    "try_extract_df_max_date_yyyymmdd",
    "try_get_last_close_price",
    "try_get_market_env_evidence",
    "try_load_json",
    "try_load_local_ohlcv",
    "try_load_paper_active_trading_policy_override",
    "try_read_json_dict",
]



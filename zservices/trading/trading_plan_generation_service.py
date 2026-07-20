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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from typing import Protocol, TypedDict, cast

import pandas as pd

from zservices.trading.trading_plan_generation_runtime import TradingPlanGenerationRuntime
from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_order_builder import (
    ExecutableOrderRow,
    ExecutableOrdersDiagnostics,
    ExecutableOrdersSummary,
)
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

JsonDict = dict[str, object]
SignalsBySymbol = dict[str, JsonDict]
ConfigValueGetter = Callable[[str, object], object]


class _SectorFeatureProviderLike(Protocol):
    def attach_sector_features_to_stock_df(
        self,
        *,
        stock_df: pd.DataFrame,
        con_code: str,
        member_date: str,
    ) -> pd.DataFrame | None: ...


class _LocalStockDataManagerLike(Protocol):
    def get_stock_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        with_indicators: bool,
    ) -> pd.DataFrame | None: ...

_SUPPORTED_RL_SERVING_READONLY_CANDIDATE_SHADOW_FIELDS = {
    "off",
    "selection_scores_raw",
    "effective_scores",
    "effective_scores_rank_based",
    "ranked_symbols",
}


class _TradingPlanGenerationConfigOverrides(TypedDict, total=False):
    max_position_size: float
    target_gross_exposure: float
    exposure_cap: float
    max_orders_per_trader: int
    max_orders_per_trader_cap: int
    max_candidate_eval_per_trader: int
    candidate_ohlcv_lookback_days: int
    enable_local_market_data_preflight: bool
    local_market_data_max_insufficient_history_symbols: int
    local_market_data_max_behind_symbols: int
    enable_offline_eval_weights: bool
    offline_eval_horizon: int
    offline_eval_max_staleness_trading_days: int
    offline_eval_carry_forward_max_staleness_trading_days: int
    market_env_weight_policy_mode: str
    market_env_weight_policy_path: str
    market_env_weight_policy_min_samples: int
    market_env_weight_policy_clip: float
    market_env_weight_policy_max_window_end_lag_days: int
    trader_rl_serving_registry_path: str
    rl_serving_readonly_candidate_shadow_field: str
    h3_formal_apply_mode: str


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
    offline_eval_horizon: int = 25
    # If offline-eval evidence is too stale vs the current as_of_date, ignore it (facts-only safeguard).
    offline_eval_max_staleness_trading_days: int = 10
    # Deprecated compatibility field. Current formal fallback is equal-weight when offline-eval
    # evidence is missing/stale/low-quality; old weight carry-forward is no longer used.
    offline_eval_carry_forward_max_staleness_trading_days: int = 30
    # Evidence quality gate: when offline-eval is present but too weak (short window / partial data / missing days),
    # do NOT overwrite formal weights; use equal-weight fallback for this run.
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
    # Sandbox compare callers may override this to avoid polluting formal evidence-backed weights.
    arbitration_weights_last_path_override: str | None = None
    arbitration_weights_history_dir_override: str | None = None
    # Research-only fair25d input. This is intentionally not loaded from SSOT: a
    # model comparison may fix four seats to equal capital without changing
    # production's evidence-driven arbitration policy.
    evaluation_seat_allocation_mode: str = "production"  # production|equal_seat
    # Phase B3-x: MarketEnv -> trader weight policy.
    # Formal production defaults to off; research compare may still override this
    # field locally for off/shadow/apply A/B evidence.
    market_env_weight_policy_mode: str = "off"
    market_env_weight_policy_path: str = ""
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


_SECTOR_FEATURE_PROVIDER_SHARED_CACHE: weakref.WeakKeyDictionary[object, _SectorFeatureProviderLike] = (
    weakref.WeakKeyDictionary()
)
_LOCAL_OHLCV_SHARED_CACHE: weakref.WeakKeyDictionary[object, dict[tuple[str, str, str], pd.DataFrame]] = (
    weakref.WeakKeyDictionary()
)


def _get_shared_sector_feature_provider(*, data_manager: object) -> _SectorFeatureProviderLike | None:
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

    from zservices.sector.sector_feature_provider import (
        SectorFeatureDataManagerLike,
        SectorFeatureProvider,
    )

    provider = SectorFeatureProvider(cast(SectorFeatureDataManagerLike, data_manager))
    try:
        _SECTOR_FEATURE_PROVIDER_SHARED_CACHE[data_manager] = provider
    except TypeError:
        return provider
    return provider


def _get_cached_local_ohlcv(
    *,
    data_manager: object,
    symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame | None:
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


def _set_cached_local_ohlcv(
    *,
    data_manager: object,
    symbol: str,
    start_date: str,
    end_date: str,
    df: pd.DataFrame,
) -> None:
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
        if value is None or not isinstance(value, (str, int, float)):
            return int(default)
        out = int(value)
    except (TypeError, ValueError, OverflowError):
        out = int(default)
    if min_value is not None:
        out = max(int(min_value), out)
    return int(out)


def _coerce_float(value: object, default: float, *, min_value: float | None = None) -> float:
    try:
        if value is None or not isinstance(value, (str, int, float)):
            return float(default)
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        out = float(default)
    if min_value is not None:
        out = max(float(min_value), out)
    return float(out)


def _get_trading_plan_config_value(
    get_config_value: ConfigValueGetter,
    cfg: TradingPlanGenerationConfig,
    field_name: str,
    default: object,
) -> object:
    return get_config_value(
        f"trading_plan_generation.{field_name}",
        getattr(cfg, field_name, default),
    )


def _get_trading_plan_float_config(
    get_config_value: ConfigValueGetter,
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
    get_config_value: ConfigValueGetter,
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
    get_config_value: ConfigValueGetter,
    cfg: TradingPlanGenerationConfig,
    field_name: str,
    default: bool,
) -> bool:
    default_eff = bool(getattr(cfg, field_name, default))
    return _coerce_bool(
        _get_trading_plan_config_value(get_config_value, cfg, field_name, default_eff),
        default_eff,
    )


def resolve_rl_serving_readonly_candidate_shadow_field_from_ssot(
    get_config_value: ConfigValueGetter,
    cfg: TradingPlanGenerationConfig,
) -> tuple[str, dict[str, object]]:
    explicit_value = get_config_value(
        "trading_plan_generation.rl_serving_readonly_candidate_shadow_field",
        None,
    )
    legacy_value = get_config_value(
        "trading_plan_generation.rl_serving_selection_scores_raw_shadow_mode",
        None,
    )

    source = "default"
    raw_value = getattr(cfg, "rl_serving_readonly_candidate_shadow_field", "off")
    legacy_compat_used = False

    if explicit_value not in {None, ""}:
        raw_value = explicit_value
        source = "ssot_current"
    elif legacy_value not in {None, ""}:
        raw_value = legacy_value
        source = "ssot_legacy_compat"
        legacy_compat_used = True

    normalized = str(raw_value or "").strip().lower() or "off"
    if normalized not in _SUPPORTED_RL_SERVING_READONLY_CANDIDATE_SHADOW_FIELDS:
        normalized = "off"

    return normalized, {
        "status": "loaded",
        "source": source,
        "legacy_compat_used": bool(legacy_compat_used),
        "current_key_present": explicit_value not in {None, ""},
        "legacy_key_present": legacy_value not in {None, ""},
        "formal_entry_only": True,
    }


_resolve_rl_serving_readonly_candidate_shadow_field_from_ssot = (
    resolve_rl_serving_readonly_candidate_shadow_field_from_ssot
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

        raw_trader_rl_registry_path = get_config_value(
            "trading_plan_generation.trader_rl_serving_registry_path",
            getattr(cfg, "trader_rl_serving_registry_path", "runtime_data/trader_rl_incumbent_registry.json"),
        )
        trader_rl_registry_path = (
            str(raw_trader_rl_registry_path or "").strip()
            or "runtime_data/trader_rl_incumbent_registry.json"
        )
        rl_shadow_field, _rl_shadow_diag = resolve_rl_serving_readonly_candidate_shadow_field_from_ssot(
            get_config_value,
            cfg,
        )
        raw_h3_apply_mode = get_config_value(
            "trading_plan_generation.h3_formal_apply_mode",
            getattr(cfg, "h3_formal_apply_mode", "off"),
        )
        h3_apply_mode = str(raw_h3_apply_mode or "").strip().lower() or "off"
        if h3_apply_mode not in {"off", "single_stable_signal", "stable_held_signals", "all_held_signals"}:
            h3_apply_mode = "off"

        overrides: _TradingPlanGenerationConfigOverrides = {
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
            "trader_rl_serving_registry_path": str(trader_rl_registry_path),
            "rl_serving_readonly_candidate_shadow_field": str(rl_shadow_field),
            "h3_formal_apply_mode": str(h3_apply_mode),
        }
        return replace(cfg, **overrides)
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return cfg


def build_trading_plan_generation_config_with_overrides(
    **overrides: object,
) -> TradingPlanGenerationConfig:
    """Build config from SSOT base, then apply explicit overrides."""
    base_cfg = _try_build_trading_plan_generation_config_from_ssot()
    if not overrides:
        return base_cfg
    replace_config: Callable[..., TradingPlanGenerationConfig] = replace
    return replace_config(base_cfg, **overrides)


def get_unified_data_manager() -> object:
    """Return the UnifiedDataManager via the canonical SSOT entrypoint.

    Note: call through the module attribute so tests can patch
    `zinfra.persistence.unified_data_manager.get_unified_data_manager` without
    patch drift.
    """
    from zinfra.persistence import unified_data_manager as udm

    # Plan generation must be replayable and must not trigger implicit downloads.
    return udm.get_local_unified_data_manager()


def normalize_iso_ymd(date_str: str) -> str | None:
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
        ts = pd.to_datetime(s, errors="coerce")
        if pd.isna(ts):
            return None
        return ts.date().isoformat()
    except (TypeError, ValueError, AttributeError):
        return None


def compute_auto_exclusions_for_snapshot(
    *,
    snapshot: Mapping[str, object],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: object | None,
) -> tuple[set[str], dict[str, object]]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_auto_exclusions as _m,
    )

    compute_auto_exclusions = _m._compute_auto_exclusions_for_snapshot
    excluded, diag = compute_auto_exclusions(
        snapshot=dict(snapshot or {}),
        as_of_date=str(as_of_date),
        cfg=cfg,
        data_manager=data_manager,
    )
    return {str(symbol) for symbol in excluded if str(symbol)}, dict(diag) if isinstance(diag, Mapping) else {}


def select_eval_candidates(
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


def redistribute_target_positions(
    *,
    weights_by_symbol: Mapping[str, float],
    target_exposure: float,
    max_position_size: float,
    max_iterations: int = 10,
) -> tuple[dict[str, float], JsonDict]:
    """Redistribute target exposure across symbols under a per-symbol cap (facts-only helper).

    Why:
    - The first-pass allocation uses proportional weights but clips at max_position_size.
      When some symbols hit the cap, the total exposure can fall well below target_exposure,
      leaving cash idle (core issue behind profitability gate failures).
    """
    diag: JsonDict = {"facts_only": True, "status": "skipped"}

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


def try_load_paper_active_trading_policy_override() -> tuple[dict[str, object] | None, str | None]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as _m,
    )

    load_override = _m._try_load_paper_active_trading_policy_override
    override, source = load_override()
    return dict(override) if isinstance(override, Mapping) else None, source


def predict_trader_rl_target_rows(**kwargs: object) -> JsonDict:
    """Thin wrapper: keep RL serving prediction patch surface in this canonical module."""
    from zservices.training.rl_serving_runtime import predict_trader_rl_target_rows

    predict_rows: Callable[..., object] = predict_trader_rl_target_rows
    result = predict_rows(**kwargs)
    return dict(result) if isinstance(result, Mapping) else {}


def build_trader_evidence_snapshot(
    *,
    as_of_date: str,
    trader_type: str,
    plan_inputs: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    signals_list: Sequence[Mapping[str, object]],
    trading_plan: Mapping[str, object] | None,
    governance: Mapping[str, object] | None,
) -> dict[str, object]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_evidence_snapshot as _m,
    )

    build_snapshot = _m._build_trader_evidence_snapshot
    result = build_snapshot(
        as_of_date=str(as_of_date),
        trader_type=str(trader_type),
        plan_inputs=dict(plan_inputs) if isinstance(plan_inputs, Mapping) else None,
        diagnostics=dict(diagnostics) if isinstance(diagnostics, Mapping) else None,
        signals_list=list(signals_list or []),
        trading_plan=dict(trading_plan) if isinstance(trading_plan, Mapping) else None,
        governance=dict(governance) if isinstance(governance, Mapping) else None,
    )
    return dict(result) if isinstance(result, Mapping) else {}


def build_trade_gate_fact(
    *,
    as_of_date: str,
    trader_type: str,
    selected_symbols: list[str],
    signals_summary: Mapping[str, object] | None,
    plan_summary: Mapping[str, object] | None,
) -> JsonDict | None:
    """Emit trade gate facts (gate_v0 default; no behavior change)."""
    try:
        from zservices.trading.trade_gate_service import get_trade_gate_service_factory

        gate = get_trade_gate_service_factory().create(gate_version_id="gate_v0")
        return gate.decide(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type),
            selected_symbols=[str(s) for s in (selected_symbols or []) if str(s)],
            signals_summary=dict(signals_summary) if isinstance(signals_summary, Mapping) else None,
            plan_summary=dict(plan_summary) if isinstance(plan_summary, Mapping) else None,
        )
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return None


def with_plan_input_seat_state_snapshot(
    *,
    plan_inputs: Mapping[str, object] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    load_json: Callable[..., object],
) -> JsonDict | None:
    """Thin wrapper: keep plan-input seat snapshot helper on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as _m,
    )

    def _load_json_dict(path: str) -> JsonDict | None:
        loaded = load_json(path)
        return dict(loaded) if isinstance(loaded, Mapping) else None

    result = _m.with_plan_input_seat_state_snapshot(
        plan_inputs=dict(plan_inputs) if isinstance(plan_inputs, Mapping) else None,
        as_of_date=str(as_of_date),
        trader_type=trader_type,
        account_config=dict(account_config) if isinstance(account_config, Mapping) else None,
        diagnostics=dict(diagnostics) if isinstance(diagnostics, Mapping) else None,
        load_json=_load_json_dict,
    )
    return dict(result) if isinstance(result, Mapping) else None


def build_order_builder_seat_state_snapshot(
    *,
    plan_inputs_payload: Mapping[str, object] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    load_json: Callable[..., object],
) -> JsonDict | None:
    """Thin wrapper: keep order-builder seat snapshot helper on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as _m,
    )

    build_snapshot = _m._build_order_builder_seat_state_snapshot

    def _load_json_dict(path: str) -> JsonDict | None:
        loaded = load_json(path)
        return dict(loaded) if isinstance(loaded, Mapping) else None

    result = build_snapshot(
        plan_inputs_payload=dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None,
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or ""),
        account_config=dict(account_config) if isinstance(account_config, Mapping) else None,
        diagnostics=dict(diagnostics) if isinstance(diagnostics, Mapping) else None,
        load_json=_load_json_dict,
    )
    return dict(result) if isinstance(result, Mapping) else None


def load_trader_weights_from_offline_eval(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    market_env_trader_suggestions: Mapping[str, object] | None = None,
) -> tuple[dict[str, float], JsonDict]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
        _load_trader_weights_from_offline_eval as _impl,
    )

    weights, diag = _impl(
        cfg=cfg,
        trader_types=trader_types,
        as_of_date=as_of_date,
        market_env_trader_suggestions=(
            dict(market_env_trader_suggestions)
            if isinstance(market_env_trader_suggestions, Mapping)
            else None
        ),
    )
    return dict(weights), dict(diag) if isinstance(diag, Mapping) else {}


def _try_attach_sector_features_best_effort(
    *,
    data_manager: object,
    symbol: str,
    end_date: str,
    df: pd.DataFrame,
) -> pd.DataFrame:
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
    data_manager: object,
    symbol: str,
    df: pd.DataFrame,
) -> pd.DataFrame:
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

        from zservices.providers.cyq_feature_provider import (
            CyqFeatureProvider,
            CyqPerfDataManagerLike,
        )

        base_df = df
        overlapping = [col for col in required_cols if col in columns]
        if overlapping:
            base_df = df.drop(columns=overlapping, errors="ignore")
        provider = CyqFeatureProvider(cast(CyqPerfDataManagerLike, data_manager))
        enriched = provider.attach_cyq_features_to_stock_df(
            stock_df=base_df,
            symbol=str(symbol),
        )
        if enriched is not None and not getattr(enriched, "empty", True):
            return enriched
    except _RECOVERABLE_TRADING_PLAN_READONLY_EXCEPTIONS:
        return df
    return df


def try_load_local_ohlcv(
    *,
    data_manager: object,
    symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame | None:
    try:
        cached = _get_cached_local_ohlcv(
            data_manager=data_manager,
            symbol=str(symbol),
            start_date=str(start_date),
            end_date=str(end_date),
        )
        if cached is not None and not cached.empty:
            return cached
        df = cast(_LocalStockDataManagerLike, data_manager).get_stock_data(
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


def try_get_last_close_price(
    *,
    data_manager: object | None,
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
        df = try_load_local_ohlcv(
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


def build_portfolio_snapshot(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    account_config: object | None,
) -> tuple[JsonDict, dict[str, float], JsonDict]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_portfolio_snapshot as _m,
    )

    build_snapshot = _m._build_portfolio_snapshot
    return build_snapshot(cfg=cfg, as_of_date=str(as_of_date), account_config=account_config)


def build_executable_orders_from_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    portfolio: Mapping[str, object],
    shares_by_symbol: dict[str, float],
    signals: Mapping[str, Mapping[str, object]],
    seat_state_snapshot: Mapping[str, object] | None = None,
    risk_hard_limits: Mapping[str, object] | None = None,
    enable_rebalance: bool = False,
) -> tuple[list[ExecutableOrderRow], ExecutableOrdersDiagnostics]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_order_builder import (
        _build_executable_orders_from_signals as _impl,
    )

    return _impl(
        as_of_date=as_of_date,
        cfg=cfg,
        portfolio=dict(portfolio),
        shares_by_symbol=shares_by_symbol,
        signals={str(symbol): dict(row) for symbol, row in signals.items()},
        seat_state_snapshot=dict(seat_state_snapshot) if isinstance(seat_state_snapshot, Mapping) else None,
        risk_hard_limits=dict(risk_hard_limits) if isinstance(risk_hard_limits, Mapping) else None,
        enable_rebalance=enable_rebalance,
    )


def build_executable_orders_summary(diag: Mapping[str, object]) -> ExecutableOrdersSummary:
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
            return str(dt.strftime("%Y%m%d"))
    except (TypeError, ValueError):
        return None
    return None


def try_extract_df_max_date_yyyymmdd(df: object) -> str | None:
    try:
        if df is None or getattr(df, "empty", True):
            return None
        idx = getattr(df, "index", None)
        if idx is not None and hasattr(idx, "max"):
            mx = idx.max()
            return _as_yyyymmdd(mx)
        # Fallback to common date columns
        if isinstance(df, pd.DataFrame):
            for col in ("date", "trade_date"):
                if col in df.columns:
                    s = df[col]
                    return _as_yyyymmdd(s.max())
    except (TypeError, ValueError, AttributeError, KeyError, IndexError):
        return None
    return None


def compute_local_ohlcv_freshness(
    *,
    data_manager: object | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
) -> JsonDict:
    """Compute observable local OHLCV freshness evidence (local SSOT only)."""
    out: JsonDict = {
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
        df = try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(sym),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        mx = try_extract_df_max_date_yyyymmdd(df)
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


def estimate_trading_days_per_year(*, as_of_date: str) -> tuple[int | None, JsonDict]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_volatility_evidence as _m,
    )

    estimate_days = _m._estimate_trading_days_per_year
    return estimate_days(as_of_date=str(as_of_date))


def compute_local_volatility_evidence(
    *,
    data_manager: object | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
    min_return_obs: int = 20,
) -> JsonDict:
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


def apply_inverse_vol_governance_to_signals(
    *,
    signals: Mapping[str, Mapping[str, object]],
    vol_evidence: Mapping[str, object],
    cfg: TradingPlanGenerationConfig,
    cap: float,
) -> tuple[dict[str, JsonDict], JsonDict]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_inverse_vol_governance as _m,
    )

    apply_governance = _m._apply_inverse_vol_governance_to_signals
    out_signals, diag = apply_governance(
        signals={str(symbol): dict(row) for symbol, row in (signals or {}).items()},
        vol_evidence=dict(vol_evidence or {}),
        cfg=cfg,
        cap=float(cap),
    )
    signal_payload: dict[str, JsonDict] = {
        str(symbol): dict(row)
        for symbol, row in out_signals.items()
        if isinstance(row, Mapping)
    }
    return signal_payload, dict(diag) if isinstance(diag, Mapping) else {}


def _apply_position_sizing_to_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    signals: Mapping[str, Mapping[str, object]],
    vol_evidence: Mapping[str, object] | None,
    mode_requested: str,
    apply_mode_requested: str,
    calibration_evidence: Mapping[str, object] | None = None,
    posterior_evidence: Mapping[str, object] | None = None,
    mode_policy_evidence: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/.

    Purpose:
    - Phase 0: introduce a deterministic, replayable position cap layer (kelly_cap_only).
    - Output facts-only diagnostics and support shadow/enforce application modes.
    """
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_position_sizing as _m,
    )

    apply_position_sizing = _m._apply_position_sizing_to_signals
    out_signals_raw, diag_raw = apply_position_sizing(
        as_of_date=str(as_of_date),
        cfg=cfg,
        signals={str(symbol): dict(row) for symbol, row in (signals or {}).items()},
        vol_evidence=dict(vol_evidence) if isinstance(vol_evidence, Mapping) else None,
        mode_requested=str(mode_requested or "off"),
        apply_mode_requested=str(apply_mode_requested or "shadow"),
        calibration_evidence=dict(calibration_evidence) if isinstance(calibration_evidence, Mapping) else None,
        posterior_evidence=dict(posterior_evidence) if isinstance(posterior_evidence, Mapping) else None,
        mode_policy_evidence=dict(mode_policy_evidence) if isinstance(mode_policy_evidence, Mapping) else None,
    )
    out_signals: SignalsBySymbol = {
        str(symbol): dict(row)
        for symbol, row in out_signals_raw.items()
        if isinstance(row, Mapping)
    } if isinstance(out_signals_raw, Mapping) else {}
    return out_signals, dict(diag_raw) if isinstance(diag_raw, Mapping) else {}


def try_get_market_env_evidence(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
    market_env_judge: object | None = None,
) -> JsonDict:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as _m,
    )

    get_evidence = _m._try_get_market_env_evidence
    return get_evidence(
        as_of_date=str(as_of_date),
        index_symbol=str(index_symbol),
        lookback_days=int(lookback_days),
        market_env_judge=market_env_judge,
    )


def load_active_market_env_daily_fact(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> tuple[JsonDict | None, JsonDict]:
    """Thin wrapper: keep MarketEnv daily facts patch surface in this canonical module."""
    from zservices.market_env.daily_facts_runtime import load_active_market_env_daily_fact

    return load_active_market_env_daily_fact(
        as_of_date=str(as_of_date),
        index_symbol=str(index_symbol),
        lookback_days=int(lookback_days),
    )


def suggest_cap_factor_from_market_env_evidence(evidence: Mapping[str, object] | None) -> float:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as _m,
    )

    suggest_cap_factor = _m._suggest_cap_factor_from_market_env_evidence
    return suggest_cap_factor(evidence=dict(evidence or {}) if evidence is not None else None)


def merge_cap_factor(*, base: float, extra: float) -> float:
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
    market_env_evidence: Mapping[str, object] | None,
    market_env_cap_factor: float,
    policy_config_override: Mapping[str, object] | None,
    policy_config_override_source: str | None,
) -> tuple[TradingPlanGenerationConfig, JsonDict]:
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as _m,
    )

    compute_config = _m._compute_effective_generation_config_for_day
    cfg_out, diag = compute_config(
        cfg=cfg,
        as_of_date=str(as_of_date),
        market_env_evidence=dict(market_env_evidence or {}) if market_env_evidence is not None else None,
        market_env_cap_factor=float(market_env_cap_factor),
        policy_config_override=dict(policy_config_override) if isinstance(policy_config_override, Mapping) else None,
        policy_config_override_source=str(policy_config_override_source or ""),
    )
    return cfg_out, dict(diag) if isinstance(diag, Mapping) else {}


def derive_market_env_trader_suggestions_from_evidence(
    *,
    as_of_date: str,
    evidence: Mapping[str, object] | None,
    traders: list[str],
) -> JsonDict:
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
    snapshot: Mapping[str, object],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: object | None,
    history_cache: dict[str, object],
    plan_inputs: Mapping[str, object] | None = None,
    account_config: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/ (avoid drift)."""
    from .trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot import (
        _build_trader_signals_from_stock_selection_snapshot as _impl,
    )

    return _impl(
        snapshot=dict(snapshot),
        trader_type=trader_type,
        as_of_date=as_of_date,
        cfg=cfg,
        data_manager=data_manager,
        history_cache=history_cache,
        plan_inputs=plan_inputs,
        account_config=account_config,
    )


def compute_team_signal_homogeneity(
    *,
    per_trader_signals: Mapping[str, Mapping[str, Mapping[str, object]]],
    ranked: list[tuple[str, float, int, float]],
    chosen: list[str],
) -> dict[str, object]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_diagnostics as _m,
    )

    compute_homogeneity = _m._compute_team_signal_homogeneity
    per_trader_payload: dict[str, dict[str, dict[str, object]]] = {
        str(trader): {
            str(symbol): dict(row)
            for symbol, row in signals.items()
        }
        for trader, signals in per_trader_signals.items()
    }
    result = compute_homogeneity(
        per_trader_signals=per_trader_payload,
        ranked=list(ranked or []),
        chosen=list(chosen or []),
    )
    return dict(result) if isinstance(result, Mapping) else {}



def compute_team_contribution_summary(
    *,
    contribs: dict[str, list[tuple[str, float, float]]],
    chosen: list[str],
    weights_by_trader: dict[str, float],
) -> dict[str, object]:
    """Thin wrapper: implementation moved to trading_plan_generation_service_modules/."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_diagnostics as _m,
    )

    compute_summary = _m._compute_team_contribution_summary
    result = compute_summary(contribs=dict(contribs or {}), chosen=list(chosen or []), weights_by_trader=dict(weights_by_trader or {}))
    return dict(result) if isinstance(result, Mapping) else {}


def _build_team_signals_from_trader_models(
    snapshot: Mapping[str, object],
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    market_env_trader_suggestions: Mapping[str, object] | None = None,
    plan_inputs: Mapping[str, object] | None = None,
    account_config: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Phase B3-2: team plan = trader signals -> arbitration weights -> fused signals."""
    # Thin wrapper: keep monkeypatch surface stable in this canonical module.
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as _m,
    )

    build_team_signals = _m._build_team_signals_from_trader_models
    return build_team_signals(
        snapshot=dict(snapshot),
        as_of_date=str(as_of_date),
        cfg=cfg,
        market_env_trader_suggestions=(
            dict(market_env_trader_suggestions) if isinstance(market_env_trader_suggestions, Mapping) else None
        ),
        plan_inputs=dict(plan_inputs) if isinstance(plan_inputs, Mapping) else None,
        account_config=dict(account_config) if isinstance(account_config, Mapping) else None,
    )


def load_team_offline_eval_verify_summary(
    *,
    cfg: TradingPlanGenerationConfig,
    per_trader_diag: Mapping[str, object],
) -> dict[str, object]:
    """Thin wrapper: keep production callers on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as _m,
    )

    load_summary = _m.load_team_offline_eval_verify_summary
    result = load_summary(
        cfg=cfg,
        per_trader_diag=dict(per_trader_diag or {}),
    )
    return dict(result) if isinstance(result, Mapping) else {}


def load_team_promotion_verify_summary() -> dict[str, object]:
    """Thin wrapper: keep production callers on the canonical import surface."""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_team_signals as _m,
    )

    load_summary = _m._load_team_promotion_verify_summary
    result = load_summary()
    return dict(result) if isinstance(result, Mapping) else {}


def extract_candidate_symbols_from_stock_selection_snapshot(
    snapshot: Mapping[str, object],
    *,
    trader_type: str,
) -> list[str]:
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, Mapping):
        return []

    if trader_type == "default":
        merged: list[str] = []
        for payload in by_trader.values():
            if not isinstance(payload, Mapping):
                continue
            syms = payload.get("selected_symbols") or []
            if isinstance(syms, list) and syms:
                merged.extend([str(s) for s in syms if str(s)])
        return dedup_keep_order(merged)

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, Mapping):
        return []
    syms = payload.get("selected_symbols") or []
    if not isinstance(syms, list):
        return []
    return [str(s) for s in syms if str(s)]


def extract_scores_from_stock_selection_snapshot(
    snapshot: Mapping[str, object],
    *,
    trader_type: str,
) -> dict[str, float]:
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, Mapping):
        return {}

    def _scores_from_payload(payload: Mapping[str, object]) -> dict[str, float]:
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
            if not isinstance(payload, Mapping):
                continue
            scores_map = _scores_from_payload(payload)
            for sym, sc in scores_map.items():
                prev = merged.get(sym)
                merged[sym] = float(sc) if prev is None else max(float(prev), float(sc))
        return merged

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, Mapping):
        return {}

    return _scores_from_payload(payload)


def try_build_trading_plan_generation_config_from_ssot() -> TradingPlanGenerationConfig:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _try_build_trading_plan_generation_config_from_ssot()


def compute_effective_generation_config_for_day(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    market_env_evidence: Mapping[str, object] | None,
    market_env_cap_factor: float,
    policy_config_override: Mapping[str, object] | None,
    policy_config_override_source: str | None,
) -> tuple[TradingPlanGenerationConfig, JsonDict]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date=as_of_date,
        market_env_evidence=market_env_evidence,
        market_env_cap_factor=market_env_cap_factor,
        policy_config_override=policy_config_override,
        policy_config_override_source=policy_config_override_source,
    )


def apply_position_sizing_to_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    signals: Mapping[str, Mapping[str, object]],
    vol_evidence: Mapping[str, object] | None,
    mode_requested: str,
    apply_mode_requested: str,
    calibration_evidence: Mapping[str, object] | None = None,
    posterior_evidence: Mapping[str, object] | None = None,
    mode_policy_evidence: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _apply_position_sizing_to_signals(
        as_of_date=as_of_date,
        cfg=cfg,
        signals={str(symbol): dict(row) for symbol, row in signals.items()},
        vol_evidence=dict(vol_evidence) if isinstance(vol_evidence, Mapping) else None,
        mode_requested=mode_requested,
        apply_mode_requested=apply_mode_requested,
        calibration_evidence=dict(calibration_evidence) if isinstance(calibration_evidence, Mapping) else None,
        posterior_evidence=dict(posterior_evidence) if isinstance(posterior_evidence, Mapping) else None,
        mode_policy_evidence=dict(mode_policy_evidence) if isinstance(mode_policy_evidence, Mapping) else None,
    )


def build_trader_signals_from_stock_selection_snapshot(
    snapshot: Mapping[str, object],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: object | None,
    history_cache: dict[str, object],
    plan_inputs: Mapping[str, object] | None = None,
    account_config: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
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
    snapshot: Mapping[str, object],
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    market_env_trader_suggestions: Mapping[str, object] | None = None,
    plan_inputs: Mapping[str, object] | None = None,
    account_config: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Public helper wrapper for split modules; preserves the legacy patch surface."""
    return _build_team_signals_from_trader_models(
        snapshot,
        as_of_date=as_of_date,
        cfg=cfg,
        market_env_trader_suggestions=market_env_trader_suggestions,
        plan_inputs=plan_inputs,
        account_config=account_config,
    )


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: object | None,
    output_dir: str,
    plan_inputs: Mapping[str, object] | None,
    config: TradingPlanGenerationConfig | None = None,
    prefer_governed_output: bool = False,
    policy_config_override: Mapping[str, object] | None = None,
    policy_config_override_source: str | None = None,
    market_env_judge: object | None = None,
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
        plan_inputs=dict(plan_inputs) if isinstance(plan_inputs, Mapping) else None,
        config=config,
        prefer_governed_output=bool(prefer_governed_output),
        policy_config_override=dict(policy_config_override) if isinstance(policy_config_override, Mapping) else None,
        policy_config_override_source=str(policy_config_override_source or "") if policy_config_override is not None else None,
        market_env_judge=market_env_judge,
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
        snapshot: Mapping[str, object],
        *,
        as_of_date: str,
        market_env_trader_suggestions: Mapping[str, object] | None = None,
        plan_inputs: Mapping[str, object] | None = None,
        account_config: Mapping[str, object] | None = None,
    ) -> tuple[SignalsBySymbol, JsonDict]:
        return _build_team_signals_from_trader_models(
            dict(snapshot),
            as_of_date=str(as_of_date),
            cfg=self._cfg,
            market_env_trader_suggestions=market_env_trader_suggestions,
            plan_inputs=plan_inputs,
            account_config=account_config,
        )


def build_default_trading_plan_generation_runtime(
    *,
    market_env_judge: object | None = None,
) -> TradingPlanGenerationRuntime:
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
        try_get_market_env_evidence=partial(
            try_get_market_env_evidence,
            market_env_judge=market_env_judge,
        ),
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



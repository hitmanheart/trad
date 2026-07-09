"""
文件路径：zservices/trading/trading_plan_generation_runtime.py
文件名：trading_plan_generation_runtime.py
文件职责：定义交易计划生成链路的运行时依赖容器，不承载交易业务逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

RuntimeDependencyCallable = Callable[..., object]
JsonDict = dict[str, object]
SignalsBySymbol = dict[str, JsonDict]


class TradingPlanGenerationConfigLike(Protocol):
    @property
    def total_value_default(self) -> float: ...

    @property
    def max_position_size(self) -> float: ...

    @property
    def target_gross_exposure(self) -> float: ...

    @property
    def exposure_cap(self) -> float: ...

    @property
    def max_orders_per_trader(self) -> int: ...

    @property
    def max_orders_per_trader_cap(self) -> int: ...

    @property
    def max_candidate_eval_per_trader(self) -> int: ...

    @property
    def candidate_ohlcv_lookback_days(self) -> int: ...

    @property
    def enable_offline_eval_weights(self) -> bool: ...

    @property
    def offline_eval_report_path(self) -> str: ...

    @property
    def offline_eval_horizon(self) -> int: ...

    @property
    def offline_eval_max_staleness_trading_days(self) -> int: ...

    @property
    def commission(self) -> float | None: ...

    @property
    def slippage(self) -> float | None: ...

    @property
    def cost_model_id(self) -> str | None: ...


class TeamDecisionCoordinatorLike(Protocol):
    def build_team_signals(
        self,
        snapshot: Mapping[str, object],
        *,
        as_of_date: str,
        market_env_trader_suggestions: Mapping[str, object] | None = None,
        plan_inputs: Mapping[str, object] | None = None,
        account_config: Mapping[str, object] | None = None,
    ) -> tuple[SignalsBySymbol, JsonDict]: ...


TradingPlanGenerationConfigFactory = Callable[..., TradingPlanGenerationConfigLike]
TeamDecisionCoordinatorFactory = Callable[..., TeamDecisionCoordinatorLike]


@dataclass(frozen=True)
class TradingPlanGenerationRuntime:
    """交易计划生成链路的显式运行时依赖边界。"""

    config_cls: TradingPlanGenerationConfigFactory
    coordinator_cls: TeamDecisionCoordinatorFactory
    apply_inverse_vol_governance: RuntimeDependencyCallable
    apply_position_sizing: RuntimeDependencyCallable
    build_executable_orders: RuntimeDependencyCallable
    build_executable_orders_summary: RuntimeDependencyCallable
    build_portfolio_snapshot: RuntimeDependencyCallable
    build_trade_gate_fact: RuntimeDependencyCallable
    build_trader_evidence_snapshot: RuntimeDependencyCallable
    build_trader_signals_from_stock_selection_snapshot: RuntimeDependencyCallable
    compute_auto_exclusions_for_snapshot: RuntimeDependencyCallable
    compute_effective_generation_config_for_day: RuntimeDependencyCallable
    compute_local_ohlcv_freshness: RuntimeDependencyCallable
    compute_local_volatility_evidence: RuntimeDependencyCallable
    derive_market_env_trader_suggestions_from_evidence: RuntimeDependencyCallable
    extract_candidate_symbols_from_stock_selection_snapshot: RuntimeDependencyCallable
    get_unified_data_manager: RuntimeDependencyCallable
    merge_cap_factor: RuntimeDependencyCallable
    suggest_cap_factor_from_market_env_evidence: RuntimeDependencyCallable
    try_build_trading_plan_generation_config_from_ssot: RuntimeDependencyCallable
    try_get_market_env_evidence: RuntimeDependencyCallable
    try_load_local_ohlcv: RuntimeDependencyCallable
    try_load_paper_active_trading_policy_override: RuntimeDependencyCallable


__all__ = [
    "RuntimeDependencyCallable",
    "TeamDecisionCoordinatorFactory",
    "TeamDecisionCoordinatorLike",
    "TradingPlanGenerationConfigFactory",
    "TradingPlanGenerationConfigLike",
    "TradingPlanGenerationRuntime",
]

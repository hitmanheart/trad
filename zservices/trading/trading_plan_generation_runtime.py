"""
文件路径：zservices/trading/trading_plan_generation_runtime.py
文件名：trading_plan_generation_runtime.py
文件职责：定义交易计划生成链路的运行时依赖容器，不承载交易业务逻辑。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

RuntimeDependencyCallable = Callable[..., object]


@dataclass(frozen=True)
class TradingPlanGenerationRuntime:
    """交易计划生成链路的显式运行时依赖边界。"""

    config_cls: type[Any]
    coordinator_cls: type[Any]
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


__all__ = ["RuntimeDependencyCallable", "TradingPlanGenerationRuntime"]

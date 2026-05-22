"""
文件路径：zservices/trading/trading_plan_generation_runtime.py
文件名：trading_plan_generation_runtime.py
文件职责：定义交易计划生成链路的运行时依赖容器，不承载交易业务逻辑。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TradingPlanGenerationRuntime:
    """交易计划生成链路的显式运行时依赖边界。"""

    config_cls: Any
    coordinator_cls: Any
    apply_inverse_vol_governance: Callable[..., Any]
    apply_position_sizing: Callable[..., Any]
    build_executable_orders: Callable[..., Any]
    build_executable_orders_summary: Callable[..., Any]
    build_portfolio_snapshot: Callable[..., Any]
    build_trade_gate_fact: Callable[..., Any]
    build_trader_evidence_snapshot: Callable[..., Any]
    build_trader_signals_from_stock_selection_snapshot: Callable[..., Any]
    compute_auto_exclusions_for_snapshot: Callable[..., Any]
    compute_effective_generation_config_for_day: Callable[..., Any]
    compute_local_ohlcv_freshness: Callable[..., Any]
    compute_local_volatility_evidence: Callable[..., Any]
    derive_market_env_trader_suggestions_from_evidence: Callable[..., Any]
    extract_candidate_symbols_from_stock_selection_snapshot: Callable[..., Any]
    get_unified_data_manager: Callable[..., Any]
    merge_cap_factor: Callable[..., Any]
    risk_thresholds_from_ssot: Callable[..., Any]
    suggest_cap_factor_from_market_env_evidence: Callable[..., Any]
    try_build_trading_plan_generation_config_from_ssot: Callable[..., Any]
    try_get_market_env_evidence: Callable[..., Any]
    try_load_local_ohlcv: Callable[..., Any]
    try_load_paper_active_trading_policy_override: Callable[..., Any]


__all__ = ["TradingPlanGenerationRuntime"]

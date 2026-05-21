"""
文件路径：zservices/trading/trading_plan_generation_shared.py
文件名：trading_plan_generation_shared.py
文件职责：承载 TradingPlan 生成主 facade 与实现子模块共享的低层纯 helper，避免子模块回头依赖主 facade。
"""

from __future__ import annotations

from typing import Any

from config import unified_config_v2 as unified_config


def _resolve_cost_model(cfg: Any) -> tuple[float, float, str]:
    """
    Resolve (commission, slippage) with SSOT fallback.

    SSOT: config.unified_config_v2.get_backtest_config().{commission, slippage}
    """
    commission_override = cfg.commission
    slippage_override = cfg.slippage
    if commission_override is not None and slippage_override is not None:
        return (
            float(commission_override),
            float(slippage_override),
            "explicit(trading_plan_generation_config)",
        )

    bt = unified_config.get_backtest_config()
    commission = (
        float(bt.commission)
        if commission_override is None
        else float(commission_override)
    )
    slippage = (
        float(bt.slippage)
        if slippage_override is None
        else float(slippage_override)
    )
    return commission, slippage, "ssot(config.backtest)"


def _build_cost_model_snapshot(cfg: Any) -> dict[str, Any]:
    """Return a JSON-able snapshot for plan_metadata.cost_model."""
    commission, slippage, source = _resolve_cost_model(cfg)
    return {
        "model_id": str(getattr(cfg, "cost_model_id", "") or "cn_a_stock_v0"),
        "commission": float(commission),
        "slippage": float(slippage),
        "transaction_cost_rate": float(commission) + float(slippage),
        "source": str(source),
    }


__all__ = ["_build_cost_model_snapshot", "_resolve_cost_model"]

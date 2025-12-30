"""
文件路径：scripts/ai/generate_trading_plan_from_trader.py
文件名：generate_trading_plan_from_trader.py
主要功能/职责：迁移 shim（兼容旧导入路径），委托到 canonical 计划生成服务。
"""

from __future__ import annotations

from typing import Any


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: Any | None,
    output_dir: str,
    plan_inputs: dict[str, Any] | None,
) -> None:
    from zservices.trading.trading_plan_generation_service import (
        generate_trading_plan_for_date as _impl,
    )

    _impl(
        as_of_date=as_of_date,
        trader_types=trader_types,
        account_config=account_config,
        output_dir=output_dir,
        plan_inputs=plan_inputs,
    )


__all__ = ["generate_trading_plan_for_date"]

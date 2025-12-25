"""
文件路径: strategies/strategy_selector_factory.py
文件名: strategy_selector_factory.py
主要职责: 策略选择器工厂（契约/兼容层），按 selector_type 创建 StrategySelector。
"""

from __future__ import annotations

from typing import Any

from strategies.strategy_evaluator_selector import StrategySelector


def create_strategy_selector(
    selector_type: str = "adaptive", config: dict[str, Any] | None = None
) -> StrategySelector:
    """创建策略选择器（契约：返回 StrategySelector；非法 selector_type 抛异常）。"""
    config = config or {}

    allowed = {"adaptive", "default"}
    if selector_type not in allowed:
        raise ValueError(f"Unsupported selector_type: {selector_type}")

    selector = StrategySelector()

    criteria = config.get("selection_criteria")
    if isinstance(criteria, dict) and criteria:
        selector.update_selection_criteria(criteria)

    return selector

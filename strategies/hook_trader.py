#!/usr/bin/env python3
"""HookTrader - 带钩子的交易员示例实现

这是一个展示如何使用BaseTrader钩子机制的示例交易员实现。
它演示了在决策前后的自定义逻辑执行。
"""

from collections.abc import Mapping
from typing import SupportsFloat, cast

from share.exceptions.core_exceptions import DecisionLogicError
from strategies.base_trader import BaseTrader


class HookTrader(BaseTrader):
    """带钩子的交易员示例实现
    演示了如何使用BaseTrader的钩子机制来扩展功能
    """

    def __init__(self, config: dict[str, object] | None = None) -> None:
        super().__init__(config)
        self.pre_hook_called = False
        self.post_hook_called = False

    def _core_decision_logic(
        self,
        data: object,
        market_data: object = None,
        portfolio: object = None,
        custom_params: dict[str, object] | None = None,
        context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """核心决策逻辑：
        - 价格 > 150, 卖出
        - 价格 < 50, 买入
        - 其他情况，持有
        """
        _ = (market_data, portfolio, custom_params, context)
        payload = data if isinstance(data, Mapping) else {}
        price = payload.get("price")
        if price is None:
            raise DecisionLogicError("Price is missing in decision logic.")
        price_value = float(cast(SupportsFloat, price))

        if price_value > 150:
            return {"action": "sell", "amount": 10}
        if price_value < 50:
            return {"action": "buy", "amount": 10}
        return {"action": "hold"}

    def _pre_decision_hooks(self, data: object) -> None:
        """在决策前记录一条日志"""
        self.logger.info("HookTrader: Pre-decision hook called with data: %s", data)
        self.pre_hook_called = True

    def _post_decision_hooks(self, data: object, decision: dict[str, object]) -> None:
        """在决策后记录决策结果"""
        self.logger.info("HookTrader: Post-decision hook called with decision: %s", decision)
        self.post_hook_called = True

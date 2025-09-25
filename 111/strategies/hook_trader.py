import logging

from core.exceptions import DecisionLogicError
from strategies.base_trader import BaseTrader


class HookTrader(BaseTrader):
    """
    一个具体的交易者实现，用于演示 pre/post decision hooks 的用法。
    """

    def __init__(self, config=None):
        super().__init__(config)
        self.pre_hook_called = False
        self.post_hook_called = False
        self.logger = logging.getLogger(self.__class__.__name__)

    def _validate_data(self, data):
        """简单的数据验证。"""
        if "price" not in data:
            raise ValueError("Missing 'price' in data")

    def _core_decision_logic(self, data, market_data=None, portfolio=None):
        """
        核心决策逻辑：
        - 价格 > 150, 卖出
        - 价格 < 50, 买入
        - 其他情况，持有
        """
        price = data.get("price")
        if price is None:
            raise DecisionLogicError("Price is missing in decision logic.")

        if price > 150:
            return {"action": "sell", "amount": 10}
        elif price < 50:
            return {"action": "buy", "amount": 10}
        else:
            return {"action": "hold"}

    def _pre_decision_hooks(self, data):
        """在决策前记录一条日志。"""
        self.logger.info(f"HookTrader: Pre-decision hook called with data: {data}")
        self.pre_hook_called = True

    def _post_decision_hooks(self, data, decision):
        """在决策后记录决策结果。"""
        self.logger.info(f"HookTrader: Post-decision hook called with decision: {decision}")
        self.post_hook_called = True

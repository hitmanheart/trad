import logging
from typing import Dict, Any
from strategies.base_trader import BaseTrader
from core.exceptions import DataValidationError, DecisionLogicError

class SimpleTrader(BaseTrader):
    """
    一个简单的交易员实现，用于演示如何继承和扩展 BaseTrader。
    """

    def __init__(self, config=None):
        super().__init__(config)
        self.logger = logging.getLogger(self.__class__.__name__)

    def _validate_data(self, data: Any) -> None:
        """
        验证输入数据是否包含'price'字段。
        """
        super()._validate_data(data)
        if 'price' not in data or data['price'] <= 0:
            raise DataValidationError("输入数据缺少有效的'price'字段。")

    def _core_decision_logic(self, data: Any) -> Dict[str, Any]:
        """
        一个非常简单的决策逻辑：
        - 如果价格低于10，则买入。
        - 如果价格高于20，则卖出。
        - 否则，持有。
        """
        try:
            price = data['price']
            if price < 10:
                return {"action": "buy", "amount": 100, "price": price, "confidence": 0.8}
            elif price > 20:
                return {"action": "sell", "amount": 100, "price": price, "confidence": 0.8}
            else:
                return self.generate_empty_decision()
        except KeyError as e:
            raise DecisionLogicError(f"决策逻辑中缺少必要的数据: {e}")

    def _update_state(self, trade_decision: Dict[str, Any]) -> None:
        """
        更新交易员的内部状态。
        """
        super()._update_state(trade_decision)
        self.logger.info(f"SimpleTrader 状态已根据决策更新: {trade_decision}")

    def _log_metrics(self, trade_decision: Dict[str, Any]) -> None:
        """
        记录特定于此交易员的指标。
        """
        super()._log_metrics(trade_decision)
        if trade_decision['action'] != 'hold':
            self.logger.info(f"SimpleTrader 记录了交易活动: {trade_decision['action']}")
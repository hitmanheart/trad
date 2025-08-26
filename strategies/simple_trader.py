import logging
from typing import Any, Dict, List

from core.exceptions import DataValidationError, DecisionLogicError
from strategies.base_trader import BaseTrader


class SimpleTrader(BaseTrader):
    """
    一个简单的交易员实现，根据单个标的的价格进行决策。
    它只处理分配给它的第一个标的。
    """

    def __init__(self, config=None):
        super().__init__(config)
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # 从配置中获取参数，支持两种配置格式
        params = (self.config.get("params", {}) if isinstance(self.config, dict) else {})
        self.price_field = params.get("price_field", "close")
        self.buy_threshold = params.get("buy_threshold", 10)
        self.sell_threshold = params.get("sell_threshold", 20)

        self.logger.info(f"[SimpleTrader] Initialized with params: price_field={self.price_field}, buy_threshold={self.buy_threshold}, sell_threshold={self.sell_threshold}")


    def _validate_data(self, data: Any) -> None:
        """
        验证输入数据是否为字典。
        """
        super()._validate_data(data)
        if not isinstance(data, dict):
            raise DataValidationError("输入数据必须是字典格式。")

    def _core_decision_logic(self, data: Any, portfolio: Any = None) -> Dict[str, Any]:
        """
        一个简单的决策逻辑，根据传入的标的价格生成目标持仓信号。
        - 如果价格低于10，则买入。
        - 如果价格高于20，则卖出。
        - 否则，不产生信号，意味着维持现有仓位。
        """
        # 由于 StrategyManager 已经为每个标的单独调用此方法，
        # 此处的 'data' 就是该标的的数据字典。
        asset_data = data

        if not isinstance(asset_data, dict):
            self.logger.warning(
                f"数据格式不正确，应为字典。收到的类型: {type(asset_data)}"
            )
            return self.generate_empty_decision()

        try:
            price = asset_data.get(self.price_field)
            self.logger.info(f"Extracted price: {price}")
            
            if price is None:
                self.logger.warning(
                    f"价格字段 '{self.price_field}' 在数据中未找到: {asset_data}"
                )
                return self.generate_empty_decision()

            # 策略逻辑：当价格低于买入阈值时，设定一个较高的目标仓位；高于卖出阈值时清仓。
            # 注意：target_position 表示期望的资产占总投资组合价值的比例。
            if price < self.buy_threshold:
                # 当价格低于阈值时，计划将投资组合的80%资金分配给该资产
                return {"action": "rebalance", "target_position": 0.8} 
            elif price > self.sell_threshold:
                # 当价格高于阈值时，清空该资产的全部头寸
                return {"action": "rebalance", "target_position": 0.0} 
            else:
                # 价格在阈值之间，保持现有仓位不变
                return {"action": "hold", "target_position": None}

        except Exception as e:
            self.logger.error(f"SimpleTrader决策逻辑出错: {e}", exc_info=True)
            raise DecisionLogicError(f"执行简单决策逻辑失败: {e}") from e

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
        if trade_decision and trade_decision.get("action") != "hold":
            self.logger.info(f"SimpleTrader generated signals: {trade_decision}")

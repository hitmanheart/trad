import json
import logging

from enum import Enum
from typing import Any, Dict

from core.exceptions import (
DataValidationError,
DecisionLogicError,
TraderConfigError,
TraderInitializationError,
TraderStatusError,
)


class TraderStatus(Enum):

    class BaseTrader:
"""交易员基类，所有交易员类型的抽象基类"""
    pass

        def __init__(self, config=None):
"""初始化交易员"""
            try:
                if config is not None and not isinstance(config, dict):
raise TraderConfigError("Config must be a dictionary or None.")

                    self.config = config or {}
                    self.name = self.config.get("name", self.__class__.__name__)
                    self.risk_manager = None
                    self.logger = logging.getLogger(self.name)
self.logger.info(f"Trader '{self.name}' created with status {self.status.name}.")

                    self._decision_stats = {
"total_decisions": 0,
"buy_decisions": 0,
"sell_decisions": 0,
"hold_decisions": 0,
"errors": 0,
}
                    except Exception as e:
raise TraderInitializationError(f"Failed to initialize trader {self.__class__.__name__}: {e}") from e

                        def _transition_to(self, new_status: TraderStatus):
"""
统一处理状态转换和日志记录。
- 检查新状态的有效性。
- 仅在状态实际改变时记录日志并更新。
"""
                            if not isinstance(new_status, TraderStatus):
self.logger.error(f"Attempted to transition to an invalid status type: {type(new_status)}")
raise TraderStatusError(f"Invalid status type: {type(new_status)}")

                                if self.status != new_status:
self.logger.info(f"Trader '{self.name}' status changed from {self.status.name} to {new_status.name}")
                                    self.status = new_status

                                    def initialize(self):
"""初始化交易员，子类可以重写此方法"""
self.logger.info(f"Trader {self.name} is initializing.")
self.logger.info(f"Trader {self.name} has been initialized.")

                                        def make_decision(self, data, market_data=None, portfolio=None):
"""
执行交易的核心逻辑，采用模板方法模式。
"""
self.logger.debug(f"Attempting to make decision with data: {data}")
self.logger.warning(
f"Trader {self.name} is not in a runnable state (current: {self.status.value}). Aborting decision."
)
return self.generate_empty_decision()

                                                if self.status == TraderStatus.INITIALIZED:
self._transition_to(TraderStatus.RUNNING)

                                                    try:
                                                        self._decision_stats["total_decisions"] += 1
self.logger.debug("Validating input data...")
self._validate_data(data)

self.logger.debug("Executing pre-decision hooks...")
self._pre_decision_hooks(data)

self.logger.debug("Executing core decision logic...")

self.logger.debug("Executing post-decision hooks...")
self._post_decision_hooks(data, trade_decision)

self.logger.debug("Updating state...")
self._update_state(trade_decision)

self._log_metrics(trade_decision)

self._update_decision_stats(trade_decision)

return trade_decision

                                                        except (DataValidationError, DecisionLogicError) as e:
self._transition_to(TraderStatus.ERROR)
                                                            self._decision_stats["errors"] += 1
self._handle_error(e)
return self.generate_empty_decision()
                                                            except Exception as e:
self._transition_to(TraderStatus.ERROR)
                                                                self._decision_stats["errors"] += 1
self._handle_error(e)
return self.generate_empty_decision()

                                                                def _validate_data(self, data: Any) -> None:
"""
验证输入数据的钩子方法。
子类可以覆盖此方法以实现自定义的数据验证。
能同时处理字典和带有.data属性的对象。
"""
                                                                    if data is None:
raise DataValidationError("Input data cannot be None")

                                                                        # For event-driven backtesting, data is a dict (market_snapshot)
                                                                        if isinstance(data, dict) and not data:
raise DataValidationError("Input data dictionary cannot be empty")
                                                                            # For vectorized backtesting, data might be an object with a .data attribute (like MarketData)
                                                                        elif (hasattr(data, "data") and data.data is None) or not data.data:
raise DataValidationError("Input data attribute cannot be None or empty")
                                                                        else:
                                                                            # Fallback for other types, might need adjustment based on usage
pass

                                                                            def _core_decision_logic(self, data: Any, market_data: Any = None, portfolio: Any = None) -> Dict[str, Any]:
"""
核心交易决策逻辑，必须由子类实现。

Args:
data (Any): 当前市场快照数据。
market_data (Any): 完整的市场数据对象，用于访问历史数据。
portfolio (Any): 当前投资组合状态。

Returns:
Dict[str, Any]: 交易决策字典。
"""
raise NotImplementedError("Subclasses must implement the _core_decision_logic method")

                                                                                        def _pre_decision_hooks(self, data: Any) -> None:
"""
在核心决策逻辑执行前的钩子方法。
子类可以覆盖此方法以实现自定义的预处理逻辑。
"""

                                                                                            def _post_decision_hooks(self, data: Any, decision: Dict[str, Any]) -> None:
"""
在核心决策逻辑执行后的钩子方法。
子类可以覆盖此方法以实现自定义的后处理逻辑。
"""

                                                                                                def _update_state(self, trade_decision: Dict[str, Any]) -> None:
"""
更新交易后状态的钩子方法。
子类可以覆盖此方法以管理自身状态。
"""

                                                                                                    def _log_metrics(self, trade_decision: Dict[str, Any]) -> None:
"""
记录性能和交易指标的钩子方法。
"""
self.logger.info(f"METRICS: {json.dumps(metrics)}")

                                                                                                        def _handle_error(self, error: Exception) -> None:
"""
统一的异常处理钩子方法。
"""
                                                                                                            self.logger.error(f"An error occurred during decision making: {error}", exc_info=True)

                                                                                                            def _update_decision_stats(self, decision: Dict[str, Any]) -> None:
"""更新决策统计信息"""
                                                                                                                    self._decision_stats["buy_decisions"] += 1
                                                                                                                elif action == "sell":
                                                                                                                    self._decision_stats["sell_decisions"] += 1
                                                                                                                else:
                                                                                                                    self._decision_stats["hold_decisions"] += 1

                                                                                                                    def get_decision_stats(self) -> Dict[str, int]:
"""获取决策统计信息"""
return self._decision_stats.copy()

                                                                                                                        def generate_empty_decision(self):
"""生成空决策（不进行任何交易）"""
return {"action": "hold", "position": 0.0, "amount": 0, "price": 0.0, "confidence": 0.0}

                                                                                                                            def get_status(self) -> TraderStatus:
"""获取当前交易员状态"""
return self.status

                                                                                                                                def shutdown(self):
"""关闭交易员，将状态设置为STOPPED"""
self.logger.info(f"Trader {self.name} is shutting down.")

                                                                                                                                    def recover(self):
"""从ERROR状态恢复"""
                                                                                                                                        if self.status == TraderStatus.ERROR:
self.logger.info(f"Trader {self.name} is recovering from ERROR state.")
self._transition_to(TraderStatus.RUNNING)
return True
self.logger.warning(f"Trader {self.name} is not in a recoverable state (current: {self.status.value}).")
return False

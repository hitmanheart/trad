import json
import logging
from enum import Enum, auto
from typing import Any

from core.exceptions import (
    DataValidationError,
    DecisionLogicError,
    TraderConfigError,
    TraderInitializationError,
    TraderStatusError,
)

# 配置日志记录器
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)


class TraderStatus(Enum):
    """
    定义交易员所有可能的状态，确保状态转换的类型安全。
    """

    CREATED = auto()
    INITIALIZED = auto()
    RUNNING = auto()
    PAUSED = auto()
    STOPPED = auto()
    ERROR = auto()


class BaseTrader:
    """
    交易员基类，为所有具体交易策略提供一个统一的结构和生命周期管理。

    该基类采用模板方法模式，定义了决策制定的骨架，同时允许子类通过
    重写特定的钩子方法（如 _core_decision_logic）来定制行为。

    Attributes:
        config (Dict[str, Any]): 交易员的配置字典。
        name (str): 交易员的名称。
        status (TraderStatus): 交易员的当前状态。
        logger (logging.Logger): 用于记录日志的记录器实例。
        risk_manager (Optional[Any]): 关联的风险管理器（待实现）。
        _decision_stats (Dict[str, int]): 内部决策统计。
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化交易员实例。

        Args:
            config: 包含交易员配置的字典。

        Raises:
            TraderConfigError: 如果配置不是有效的字典。
            TraderInitializationError: 如果初始化过程中发生任何其他错误。
        """
        try:
            if config is not None and not isinstance(config, dict):
                raise TraderConfigError("Config must be a dictionary or None.")

            self.config: dict[str, Any] = config or {}
            self.name: str = self.config.get("name", self.__class__.__name__)
            self.logger = logging.getLogger(self.name)

            self.status: TraderStatus = TraderStatus.CREATED
            self.risk_manager: Any | None = None  # 待具体实现

            self._decision_stats: dict[str, int] = {
                "total_decisions": 0,
                "buy_decisions": 0,
                "sell_decisions": 0,
                "hold_decisions": 0,
                "errors": 0,
            }
            self.logger.info(f"Trader '{self.name}' created with status {self.status.name}.")

        except Exception as e:
            raise TraderInitializationError(
                f"Failed to initialize trader {self.__class__.__name__}: {e}"
            ) from e

    def _transition_to(self, new_status: TraderStatus) -> None:
        """
        处理状态转换，确保转换的有效性并记录日志。

        Args:
            new_status: 目标状态。

        Raises:
            TraderStatusError: 如果目标状态类型无效。
        """
        if not isinstance(new_status, TraderStatus):
            self.logger.error(
                f"Attempted to transition to an invalid status type: {type(new_status)}"
            )
            raise TraderStatusError(f"Invalid status type: {type(new_status)}")

        if self.status != new_status:
            self.logger.info(
                f"Trader '{self.name}' status changed from {self.status.name} to {new_status.name}"
            )
            self.status = new_status

    def initialize(self) -> None:
        """
        初始化交易员，准备运行。子类可以重写此方法以添加自定义初始化逻辑。
        """
        self.logger.info(f"Trader {self.name} is initializing.")
        # 在这里可以添加加载模型、连接数据源等逻辑
        self._transition_to(TraderStatus.INITIALIZED)
        self.logger.info(f"Trader {self.name} has been initialized.")

    def make_decision(
        self, data: Any, market_data: Any = None, portfolio: Any = None
    ) -> dict[str, Any]:
        """
        执行交易决策的核心模板方法。

        Args:
            data: 当前市场快照或相关数据。
            market_data: 完整的市场数据上下文。
            portfolio: 当前的投资组合状态。

        Returns:
            一个包含交易决策的字典。
        """
        self.logger.debug(f"Attempting to make decision with data: {data}")

        if self.status not in [TraderStatus.INITIALIZED, TraderStatus.RUNNING]:
            self.logger.warning(
                f"Trader {self.name} is not in a runnable state "
                f"(current: {self.status.name}). Aborting decision."
            )
            return self.generate_empty_decision("Not in runnable state")

        if self.status == TraderStatus.INITIALIZED:
            self._transition_to(TraderStatus.RUNNING)

        try:
            self._decision_stats["total_decisions"] += 1

            self.logger.debug("Validating input data...")
            self._validate_data(data)

            self.logger.debug("Executing pre-decision hooks...")
            self._pre_decision_hooks(data)

            self.logger.debug("Executing core decision logic...")
            trade_decision = self._core_decision_logic(data, market_data, portfolio)

            self.logger.debug("Executing post-decision hooks...")
            self._post_decision_hooks(data, trade_decision)

            self.logger.debug("Updating state...")
            self._update_state(trade_decision)

            self._log_metrics(trade_decision)
            self._update_decision_stats(trade_decision)

            return trade_decision

        except (DataValidationError, DecisionLogicError) as e:
            self._decision_stats["errors"] += 1
            self._handle_error(e)
            self._transition_to(TraderStatus.ERROR)
            return self.generate_empty_decision(str(e))
        except Exception as e:
            self._decision_stats["errors"] += 1
            self._handle_error(e)
            self._transition_to(TraderStatus.ERROR)
            return self.generate_empty_decision(f"Unhandled exception: {e}")

    def _validate_data(self, data: Any) -> None:
        """
        钩子方法：验证输入数据。子类可以重写以实现自定义验证。
        """
        if data is None:
            raise DataValidationError("Input data cannot be None")
        if isinstance(data, dict) and not data:
            raise DataValidationError("Input data dictionary cannot be empty")

    def _core_decision_logic(
        self, data: Any, market_data: Any = None, portfolio: Any = None
    ) -> dict[str, Any]:
        """
        核心决策逻辑，必须由子类实现。
        """
        raise NotImplementedError("Subclasses must implement the _core_decision_logic method")

    def _pre_decision_hooks(self, data: Any) -> None:
        """钩子方法：在核心决策之前执行。"""
        pass

    def _post_decision_hooks(self, data: Any, decision: dict[str, Any]) -> None:
        """钩子方法：在核心决策之后执行。"""
        pass

    def _update_state(self, trade_decision: dict[str, Any]) -> None:
        """钩子方法：更新内部状态。"""
        pass

    def _log_metrics(self, trade_decision: dict[str, Any]) -> None:
        """钩子方法：记录性能指标。"""
        action = trade_decision.get("action", "hold")
        confidence = trade_decision.get("confidence", 0.0)
        metrics = {"action": action, "confidence": confidence}
        self.logger.info(f"METRICS: {json.dumps(metrics)}")

    def _handle_error(self, error: Exception) -> None:
        """钩子方法：统一处理异常。"""
        self.logger.error(f"An error occurred during decision making: {error}", exc_info=True)

    def _update_decision_stats(self, decision: dict[str, Any]) -> None:
        """更新决策统计。"""
        action = decision.get("action", "hold").lower()
        if action == "buy":
            self._decision_stats["buy_decisions"] += 1
        elif action == "sell":
            self._decision_stats["sell_decisions"] += 1
        else:
            self._decision_stats["hold_decisions"] += 1

    def get_decision_stats(self) -> dict[str, int]:
        """获取决策统计信息。"""
        return self._decision_stats.copy()

    def generate_empty_decision(self, reason: str = "No action taken") -> dict[str, Any]:
        """生成一个空的或默认的决策。"""
        return {
            "action": "hold",
            "position": 0.0,
            "amount": 0,
            "price": 0.0,
            "confidence": 0.0,
            "reason": reason,
        }

    def get_status(self) -> TraderStatus:
        """获取当前交易员状态。"""
        return self.status

    def shutdown(self) -> None:
        """关闭交易员。"""
        self.logger.info(f"Trader {self.name} is shutting down.")
        self._transition_to(TraderStatus.STOPPED)

    def recover(self) -> bool:
        """从 ERROR 状态恢复。"""
        if self.status == TraderStatus.ERROR:
            self.logger.info(f"Trader {self.name} is recovering from ERROR state.")
            self._transition_to(TraderStatus.RUNNING)
            return True
        self.logger.warning(
            f"Trader {self.name} is not in a recoverable state (current: {self.status.name})."
        )
        return False


# --- 单元测试 ---
if __name__ == "__main__":

    class MockTrader(BaseTrader):
        """用于测试的模拟交易员子类。"""

        def _core_decision_logic(
            self, data: Any, market_data: Any = None, portfolio: Any = None
        ) -> dict[str, Any]:
            price = data.get("price")
            if price is None:
                raise DataValidationError("Price is missing from data")
            if price > 100:
                return {"action": "sell", "confidence": 0.8}
            elif price < 90:
                return {"action": "buy", "confidence": 0.9}
            else:
                return {"action": "hold", "confidence": 0.5}

    print("--- Running BaseTrader Unit Tests ---")

    # 1. 测试初始化
    print("\n1. Testing Initialization...")
    try:
        trader = MockTrader(config={"name": "TestTrader"})
        assert trader.name == "TestTrader"
        assert trader.get_status() == TraderStatus.CREATED
        print("  - PASSED: Initialization successful.")
    except Exception as e:
        print(f"  - FAILED: Initialization failed with {e}")

    # 2. 测试状态转换
    print("\n2. Testing State Transitions...")
    trader.initialize()
    assert trader.get_status() == TraderStatus.INITIALIZED
    print("  - PASSED: CREATED -> INITIALIZED")

    trader.make_decision({"price": 95})
    assert trader.get_status() == TraderStatus.RUNNING
    print("  - PASSED: INITIALIZED -> RUNNING (on first decision)")

    # 3. 测试决策逻辑
    print("\n3. Testing Decision Logic...")
    buy_decision = trader.make_decision({"price": 85})
    assert buy_decision["action"] == "buy"
    print(f"  - PASSED: Buy decision correct ({buy_decision})")

    sell_decision = trader.make_decision({"price": 105})
    assert sell_decision["action"] == "sell"
    print(f"  - PASSED: Sell decision correct ({sell_decision})")

    hold_decision = trader.make_decision({"price": 95})
    assert hold_decision["action"] == "hold"
    print(f"  - PASSED: Hold decision correct ({hold_decision})")

    # 4. 测试错误处理
    print("\n4. Testing Error Handling...")
    error_decision = trader.make_decision({"wrong_key": 1})  # 触发 DataValidationError
    assert trader.get_status() == TraderStatus.ERROR
    assert error_decision["action"] == "hold"
    assert "Price is missing" in error_decision["reason"]
    print("  - PASSED: Error state transition and empty decision on error.")

    # 5. 测试恢复
    print("\n5. Testing Recovery...")
    recovered = trader.recover()
    assert recovered is True
    assert trader.get_status() == TraderStatus.RUNNING
    print("  - PASSED: Recovery from ERROR state successful.")

    # 6. 测试统计
    print("\n6. Testing Decision Stats...")
    stats = trader.get_decision_stats()
    assert stats["total_decisions"] == 5  # 3 good, 1 bad, 1 after recovery
    assert stats["buy_decisions"] == 1
    assert stats["sell_decisions"] == 1
    assert stats["hold_decisions"] == 2  # 1 good, 1 from error
    assert stats["errors"] == 1
    print(f"  - PASSED: Decision stats are correct ({stats})")

    # 7. 测试关闭
    print("\n7. Testing Shutdown...")
    trader.shutdown()
    assert trader.get_status() == TraderStatus.STOPPED
    print("  - PASSED: Shutdown successful.")

    print("\n--- All BaseTrader Unit Tests Passed ---")

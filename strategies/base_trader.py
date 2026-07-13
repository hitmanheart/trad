#!/usr/bin/env python3
"""交易员基类 (BaseTrader)

为所有具体交易策略提供一个统一的结构和生命周期管理
该基类采用模板方法模式，定义了决策制定的骨架，同时允许子类通过
重写特定的钩子方法（如 _core_decision_logic）来定制行为
"""

import json
from abc import ABC, abstractmethod
from enum import Enum, auto

from share.exceptions.core_exceptions import (
    DataValidationError,
    DecisionLogicError,
    TraderConfigError,
    TraderInitializationError,
    TraderStatusError,
)
from zinfra.logging import get_logger

logger = get_logger(__name__)
_BASE_TRADER_INIT_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    TraderConfigError,
)
_BASE_TRADER_DECISION_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    RuntimeError,
    TraderStatusError,
)


class TraderStatus(Enum):
    """定义交易员所有可能的状态，确保状态转换的类型安全"""

    CREATED = auto()
    INITIALIZED = auto()
    RUNNING = auto()
    PAUSED = auto()
    STOPPED = auto()
    ERROR = auto()


class BaseTrader(ABC):
    """交易员基类，为所有具体交易策略提供一个统一的结构和生命周期管理
    该基类采用模板方法模式，定义了决策制定的骨架，同时允许子类通过
    重写特定的钩子方法（如 _core_decision_logic）来定制行为
    Attributes:
        config (dict[str, object]): 交易员的配置字典
        name (str): 交易员的名称
        status (TraderStatus): 交易员的当前状态
        logger (logging.Logger): 用于记录日志的记录器实例
        risk_manager (object | None): 关联的风险管理器（待实现）
        _decision_stats (Dict[str, int]): 内部决策统计
    """

    def __init__(self, config: dict[str, object] | None = None):
        """初始化交易员实例
        Args:
            config: 包含交易员配置的字典
        Raises:
            TraderConfigError: 如果配置不是有效的字典
            TraderInitializationError: 如果初始化过程中发生任何其他错误
        """
        try:
            if config is not None and not isinstance(config, dict):
                raise TraderConfigError("Config must be a dictionary or None.")

            self.config: dict[str, object] = config or {}
            name_value = self.config.get("name")
            version_value = self.config.get("version")
            parameters_value = self.config.get("parameters")
            self.name: str = name_value if isinstance(name_value, str) else self.__class__.__name__
            self.version: str = version_value if isinstance(version_value, str) else "1.0.0"
            self.parameters: dict[str, object] = (
                parameters_value if isinstance(parameters_value, dict) else {}
            )
            self.logger = get_logger(self.name)

            self.status: TraderStatus = TraderStatus.CREATED
            self.risk_manager: object | None = None  # 待具体实现
            self._decision_stats: dict[str, int] = {
                "total_decisions": 0,
                "buy_decisions": 0,
                "sell_decisions": 0,
                "hold_decisions": 0,
                "errors": 0,
            }
            self.logger.info(
                "Trader '%s' created with status %s.",
                self.name,
                self.status.name,
            )

        except _BASE_TRADER_INIT_EXCEPTIONS as e:
            raise TraderInitializationError(
                f"Failed to initialize trader {self.__class__.__name__}: {e}",
            ) from e

    def _transition_to(self, new_status: TraderStatus) -> None:
        """处理状态转换，确保转换的有效性并记录日志
        Args:
            new_status: 目标状态
        Raises:
            TraderStatusError: 如果目标状态类型无效
        """
        if not isinstance(new_status, TraderStatus):
            self.logger.error(
                "Attempted to transition to an invalid status type: %s",
                type(new_status),
            )
            raise TraderStatusError(f"Invalid status type: {type(new_status)}")

        if self.status != new_status:
            self.logger.info(
                "Trader '%s' status changed from %s to %s",
                self.name,
                self.status.name,
                new_status.name,
            )
            self.status = new_status

    def initialize(self) -> None:
        """初始化交易员，准备运行。子类可以重写此方法以添加自定义初始化逻辑"""
        self.logger.info("Trader %s is initializing.", self.name)
        # 在这里可以添加加载模型、连接数据源等逻辑
        self._transition_to(TraderStatus.INITIALIZED)
        self.logger.info("Trader %s has been initialized.", self.name)

    def make_decision(
        self,
        data: object,
        market_data: object = None,
        portfolio: object = None,
        custom_params: dict[str, object] | None = None,
        context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """执行交易决策的核心模板方法
        Args:
            data: 当前市场快照或相关数据
            market_data: 完整的市场数据上下文
            portfolio: 当前的投资组合状态
            custom_params: 兼容增强策略的自定义参数
            context: 额外决策上下文（市场环境、宏观信息等）
        Returns:
            一个包含交易决策的字典
        """
        self.logger.debug("Attempting to make decision with data: %s", data)

        if self.status not in [TraderStatus.INITIALIZED, TraderStatus.RUNNING]:
            self.logger.warning(
                "Trader %s is not in a runnable state (current: %s). Aborting decision.",
                self.name,
                self.status.name,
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

            self.logger.debug("Preparing data...")
            processed_data = self.prepare_data(data)

            self.logger.debug("Generating signals...")
            signals = self.generate_signals(processed_data)

            self.logger.debug("Executing core decision logic...")
            try:
                trade_decision = self._core_decision_logic(
                    data,
                    market_data=market_data,
                    portfolio=portfolio,
                    custom_params=custom_params,
                    context=context,
                )
            except TypeError as e:
                # 兼容历史子类未声明 custom_params/context 的情况
                if "custom_params" in str(e) or "context" in str(e):
                    trade_decision = self._core_decision_logic(
                        data,
                        market_data=market_data,
                        portfolio=portfolio,
                    )
                else:
                    raise
            trade_decision["signals"] = signals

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
        except _BASE_TRADER_DECISION_EXCEPTIONS as e:
            self._decision_stats["errors"] += 1
            self._handle_error(e)
            self._transition_to(TraderStatus.ERROR)
            return self.generate_empty_decision(f"Unhandled exception: {e}")

    def prepare_data(self, data: object) -> object:
        """数据预处理钩子方法，子类可以重写以实现自定义数据预处理

        Args:
            data: 原始数据

        Returns:
            预处理后的数据

        """
        return data

    def generate_signals(self, data: object) -> dict[str, object]:
        """生成交易信号钩子方法，子类可以重写以实现自定义信号生成

        Args:
            data: 预处理后的数据

        Returns:
            dict: 交易信号字典

        """
        return {"default_signal": "hold"}

    def _validate_data(self, data: object) -> None:
        """钩子方法：验证输入数据。子类可以重写以实现自定义验证"""
        if data is None:
            raise DataValidationError("Input data cannot be None")
        if isinstance(data, dict) and not data:
            raise DataValidationError("Input data dictionary cannot be empty")

    @abstractmethod
    def _core_decision_logic(
        self,
        data: object,
        market_data: object = None,
        portfolio: object = None,
        custom_params: dict[str, object] | None = None,
        context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """核心决策逻辑，必须由子类实现"""
        raise NotImplementedError("Subclasses must implement the _core_decision_logic method")

    def _pre_decision_hooks(self, data: object) -> None:
        """钩子方法：在核心决策之前执行（默认空实现，子类可选重写）"""
        return None

    def _post_decision_hooks(self, data: object, decision: dict[str, object]) -> None:
        """钩子方法：在核心决策之后执行（默认空实现，子类可选重写）"""
        return None

    def _update_state(self, trade_decision: dict[str, object]) -> None:
        """钩子方法：更新内部状态（默认空实现，子类可选重写）"""
        return None

    def _log_metrics(self, trade_decision: dict[str, object]) -> None:
        """钩子方法：记录性能指标"""
        action = trade_decision.get("action", "hold")
        confidence = trade_decision.get("confidence", 0.0)
        metrics = {"action": action, "confidence": confidence}
        self.logger.info("METRICS: %s", json.dumps(metrics))

    def _handle_error(self, error: Exception) -> None:
        """钩子方法：统一处理异常"""
        self.logger.error("An error occurred during decision making: %s", error, exc_info=True)

    def _update_decision_stats(self, decision: dict[str, object]) -> None:
        """更新决策统计"""
        action = str(decision.get("action", "hold") or "hold").lower()
        if action == "buy":
            self._decision_stats["buy_decisions"] += 1
        elif action == "sell":
            self._decision_stats["sell_decisions"] += 1
        else:
            self._decision_stats["hold_decisions"] += 1

    def get_decision_stats(self) -> dict[str, int]:
        """获取决策统计信息"""
        return self._decision_stats.copy()

    def generate_empty_decision(self, reason: str = "No action taken") -> dict[str, object]:
        """生成一个空的或默认的决策"""
        return {
            "action": "hold",
            "position": 0.0,
            "amount": 0,
            "price": 0.0,
            "confidence": 0.0,
            "reason": reason,
        }

    def get_status(self) -> TraderStatus:
        """获取当前交易员状态"""
        return self.status

    def shutdown(self) -> None:
        """关闭交易员"""
        self.logger.info("Trader %s is shutting down.", self.name)
        self._transition_to(TraderStatus.STOPPED)

    def recover(self) -> bool:
        """从ERROR状态恢复"""
        if self.status == TraderStatus.ERROR:
            self.logger.info("Trader %s is recovering from ERROR state.", self.name)
            self._transition_to(TraderStatus.RUNNING)
            return True
        self.logger.warning(
            "Trader %s is not in a recoverable state (current: %s).",
            self.name,
            self.status.name,
        )
        return False

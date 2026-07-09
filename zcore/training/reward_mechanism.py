"""奖励机制 - 训练奖励计算和反馈

负责训练过程中的奖励计算，包括：
- 奖励函数定义和计算
- 奖励信号生成
- 奖励历史跟踪
- 奖励策略优化
"""

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Protocol
from uuid import uuid4

import numpy as np

# Migrated to share.types.training_types - 2024-12-19
from share.types.training_types import RewardType
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

REWARD_MECHANISM_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    FloatingPointError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
RewardContext = Mapping[str, object]


def _generate_trace_id() -> str:
    # Local trace id generator to avoid hard dependency on share.di (being retired).
    return uuid4().hex


def _as_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, bytearray, int, float, np.number)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _float_or_raise(value: object) -> float:
    if not isinstance(value, (str, bytes, bytearray, int, float, np.number)):
        raise TypeError(f"not float-like: {type(value).__name__}")
    return float(value)


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    return default


def _mapping_value(value: object) -> RewardContext:
    return value if isinstance(value, Mapping) else {}


def _optional_mapping(value: object) -> RewardContext | None:
    if value is None:
        return None
    return value if isinstance(value, Mapping) else {}


def _float_mapping(value: object) -> dict[str, float]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): _as_float(raw_value) for key, raw_value in value.items()}


def _component_mappings(value: object) -> dict[str, RewardContext]:
    if not isinstance(value, Mapping):
        raise TypeError("reward components must be a mapping")
    components: dict[str, RewardContext] = {}
    for key, raw_component in value.items():
        if not isinstance(raw_component, Mapping):
            raise TypeError("reward component entry must be a mapping")
        components[str(key)] = raw_component
    return components


class RewardSignal:
    """奖励信号类"""

    def __init__(
        self,
        reward_value: float,
        reward_type: RewardType,
        timestamp: datetime | None = None,
        metadata: Mapping[str, object] | None = None,
        context: Mapping[str, object] | None = None,
    ) -> None:
        self.reward_value = reward_value
        self.reward_type = reward_type
        self.timestamp = timestamp or datetime.now()
        self.metadata: JsonDict = dict(metadata) if metadata is not None else {}
        self.context: JsonDict = dict(context) if context is not None else {}
        self.trace_id = _generate_trace_id()

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        return {
            "reward_value": self.reward_value,
            "reward_type": self.reward_type.value,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata,
            "context": self.context,
            "trace_id": self.trace_id,
        }


class RewardFunction(Protocol):
    """奖励函数协议"""

    def calculate(
        self,
        state: object,
        action: object,
        next_state: object,
        context: RewardContext | None = None,
    ) -> float:
        """计算奖励值"""
        ...

    def get_function_info(self) -> JsonDict:
        """获取函数信息"""
        ...


class BaseRewardFunction:
    """基础奖励函数"""

    def __init__(self, name: str, weight: float = 1.0) -> None:
        self.name = name
        self.weight = weight

    def get_function_info(self) -> JsonDict:
        """获取函数信息"""
        return {
            "name": self.name,
            "weight": self.weight,
            "type": self.__class__.__name__,
        }


class ProfitRewardFunction(BaseRewardFunction):
    """基于利润的奖励函数"""

    def __init__(self, weight: float = 1.0, scale_factor: float = 1.0) -> None:
        super().__init__("profit_reward", weight)
        self.scale_factor = scale_factor

    def calculate(
        self,
        state: object,
        action: object,
        next_state: object,
        context: RewardContext | None = None,
    ) -> float:
        """计算基于利润的奖励"""
        # 从context中获取收益信息
        if context and "returns" in context:
            returns = context["returns"]
            if isinstance(returns, (list, np.ndarray)):
                total_return = np.sum(returns) if len(returns) > 0 else 0.0
            else:
                total_return = _float_or_raise(returns)
            return total_return * self.scale_factor * self.weight
        return 0.0


class RiskAdjustedRewardFunction(BaseRewardFunction):
    """风险调整奖励函数"""

    def __init__(self, weight: float = 1.0, risk_free_rate: float = 0.02) -> None:
        super().__init__("risk_adjusted_reward", weight)
        self.risk_free_rate = risk_free_rate

    def calculate(
        self,
        state: object,
        action: object,
        next_state: object,
        context: RewardContext | None = None,
    ) -> float:
        """计算风险调整奖励"""
        if context and "returns" in context:
            returns = context["returns"]
            if isinstance(returns, (list, np.ndarray)) and len(returns) > 1:
                returns_array = np.array(returns)
                excess_returns = returns_array - self.risk_free_rate / 252
                sharpe_ratio = (
                    np.mean(excess_returns) / np.std(excess_returns)
                    if np.std(excess_returns) > 0
                    else 0.0
                )
                return float(sharpe_ratio * self.weight)
        return 0.0


class DrawdownPenaltyFunction(BaseRewardFunction):
    """回撤惩罚函数"""

    def __init__(self, weight: float = -1.0, penalty_threshold: float = 0.05) -> None:
        super().__init__("drawdown_penalty", weight)
        self.penalty_threshold = penalty_threshold

    def calculate(
        self,
        state: object,
        action: object,
        next_state: object,
        context: RewardContext | None = None,
    ) -> float:
        """计算回撤惩罚"""
        if context and "returns" in context:
            returns = context["returns"]
            if isinstance(returns, (list, np.ndarray)) and len(returns) > 0:
                cumulative = np.cumprod(1 + np.array(returns))
                running_max = np.maximum.accumulate(cumulative)
                drawdown = (cumulative - running_max) / running_max
                max_drawdown = np.min(drawdown)

                # 如果回撤超过阈值，施加惩罚
                if max_drawdown < -self.penalty_threshold:
                    penalty = (max_drawdown + self.penalty_threshold) * abs(self.weight)
                    return penalty
        return 0.0


class RewardMechanism(UnifiedBaseManager):
    """奖励机制

    提供统一的奖励计算和管理功能，包括：
    - 多种奖励函数组合
    - 奖励信号生成和跟踪
    - 奖励策略优化
    - 奖励历史分析
    """

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: object | None = None,
        logger: logging.Logger | None = None,
        **kwargs: object,
    ) -> None:
        """初始化奖励机制

        Args:
            config: 配置字典
            config_manager: 配置管理器
            logger: 日志记录器
            **kwargs: 其他初始化参数

        """
        auto_initialize = kwargs.pop("auto_initialize", True)
        # 关键点：UnifiedManager 默认 auto_initialize=True，会在 super().__init__ 内部调用
        # initialize() -> 子类 _initialize()。RewardMechanism 的内部字段（如 _reward_weights）
        # 需要在 _initialize 之前建立，因此这里显式关闭 auto_initialize，并在字段就绪后再初始化。
        super().__init__(
            name="reward_mechanism",
            config=config,
            config_manager=config_manager,
            logger=logger,
            auto_initialize=False,
        )

        # 奖励配置
        self._reward_functions: dict[str, RewardFunction] = {}
        self._reward_weights: dict[str, float] = {}
        self._reward_history: list[RewardSignal] = []

        # 奖励策略配置
        self._enable_adaptive_weights = bool(self._config.get("enable_adaptive_weights", False))
        self._reward_smoothing = _as_float(self._config.get("reward_smoothing"), 0.1)
        self._reward_clipping = _optional_mapping(
            self._config.get("reward_clipping", {"min": -10.0, "max": 10.0})
        )

        # 统计信息
        self._reward_stats: JsonDict = {
            "total_rewards": 0,
            "positive_rewards": 0,
            "negative_rewards": 0,
            "average_reward": 0.0,
            "reward_variance": 0.0,
        }

        if auto_initialize:
            self.initialize(**kwargs)

    def _initialize(self, **kwargs: object) -> None:
        """初始化奖励机制"""
        # 处理配置中的权重设置
        reward_weights = self._config.get("reward_weights", {})
        if reward_weights:
            self._reward_weights.update(_float_mapping(reward_weights))

        # 注册默认奖励函数
        self._register_default_reward_functions()
        self._logger.info("奖励机制初始化完成")

    def _register_default_reward_functions(self) -> None:
        """注册默认奖励函数"""
        # 利润奖励
        profit_weight = self._reward_weights.get(
            "profit", _as_float(self._config.get("profit_weight"), 1.0)
        )
        profit_reward = ProfitRewardFunction(
            weight=profit_weight,
            scale_factor=_as_float(self._config.get("profit_scale"), 1.0),
        )
        self.register_reward_function("profit", profit_reward, profit_weight)

        # 风险调整奖励
        risk_adjusted_weight = self._reward_weights.get(
            "risk_adjusted", _as_float(self._config.get("risk_adjusted_weight"), 0.5)
        )
        risk_adjusted_reward = RiskAdjustedRewardFunction(
            weight=risk_adjusted_weight,
            risk_free_rate=_as_float(self._config.get("risk_free_rate"), 0.02),
        )
        self.register_reward_function("risk_adjusted", risk_adjusted_reward, risk_adjusted_weight)

        # 回撤惩罚
        drawdown_weight = self._reward_weights.get(
            "drawdown_penalty", _as_float(self._config.get("drawdown_penalty_weight"), -2.0)
        )
        drawdown_penalty = DrawdownPenaltyFunction(
            weight=drawdown_weight,
            penalty_threshold=_as_float(self._config.get("drawdown_threshold"), 0.05),
        )
        self.register_reward_function("drawdown_penalty", drawdown_penalty, drawdown_weight)

    def register_reward_function(
        self,
        name: str,
        reward_function: object,
        weight: float | None = None,
    ) -> None:
        """注册奖励函数

        Args:
            name: 函数名称
            reward_function: 奖励函数实例或可调用对象
            weight: 权重（如果不提供，使用函数自身的权重）

        """
        # 如果是可调用对象但不是 RewardFunction 实例，包装成 RewardFunction
        if callable(reward_function) and not hasattr(reward_function, "calculate"):
            # 创建一个简单的包装器
            class CallableRewardFunction(BaseRewardFunction):
                def __init__(
                    self,
                    func: Callable[[object], object],
                    name: str,
                    weight: float = 1.0,
                ) -> None:
                    super().__init__(name, weight)
                    self.func = func

                def calculate(
                    self,
                    state: object,
                    action: object,
                    next_state: object,
                    context: RewardContext | None = None,
                ) -> float:
                    # 对于简单的可调用对象，只传递 returns 参数
                    if context and "returns" in context:
                        return _as_float(self.func(context["returns"]))
                    return 0.0

            reward_function = CallableRewardFunction(reward_function, name, weight or 1.0)

        if not hasattr(reward_function, "calculate") or not hasattr(
            reward_function,
            "get_function_info",
        ):
            raise TypeError(f"奖励函数 {name} 不符合 RewardFunction 协议")

        self._reward_functions[name] = reward_function

        if weight is not None:
            self._reward_weights[name] = weight
        elif hasattr(reward_function, "weight"):
            self._reward_weights[name] = reward_function.weight
        else:
            self._reward_weights[name] = 1.0

        self._logger.info("注册奖励函数: %s, 权重: %s", name, self._reward_weights[name])

    def list_registered_functions(self) -> list[str]:
        """获取已注册的奖励函数名称列表

        Returns:
            已注册的奖励函数名称列表

        """
        return list(self._reward_functions.keys())

    def calculate_reward(
        self,
        state: object,
        action: object,
        next_state: object,
        context: RewardContext | None = None,
        reward_types: list[str] | None = None,
    ) -> RewardSignal:
        """计算综合奖励

        Args:
            state: 当前状态
            action: 执行的动作
            next_state: 下一状态
            context: 上下文信息
            reward_types: 指定使用的奖励类型

        Returns:
            奖励信号

        """
        if reward_types is None:
            reward_types = list(self._reward_functions.keys())

        total_reward = 0.0
        reward_components: dict[str, dict[str, object]] = {}

        # 计算各个奖励组件
        for reward_type in reward_types:
            if reward_type in self._reward_functions:
                try:
                    reward_func = self._reward_functions[reward_type]
                    component_reward = reward_func.calculate(state, action, next_state, context)
                    weight = self._reward_weights.get(reward_type, 1.0)
                    weighted_reward = component_reward * weight

                    reward_components[reward_type] = {
                        "raw_reward": component_reward,
                        "weight": weight,
                        "weighted_reward": weighted_reward,
                    }

                    total_reward += weighted_reward

                except REWARD_MECHANISM_RECOVERABLE_EXCEPTIONS as e:
                    self._logger.warning("计算奖励组件 %s 失败: %s", reward_type, e)
                    reward_components[reward_type] = {
                        "raw_reward": 0.0,
                        "weight": 0.0,
                        "weighted_reward": 0.0,
                        "error": str(e),
                    }

        # 应用奖励平滑
        if self._reward_smoothing > 0 and self._reward_history:
            last_reward = self._reward_history[-1].reward_value
            total_reward = (
                1 - self._reward_smoothing
            ) * total_reward + self._reward_smoothing * last_reward

        # 应用奖励裁剪
        if self._reward_clipping:
            min_reward = _as_float(self._reward_clipping.get("min"), float("-inf"))
            max_reward = _as_float(self._reward_clipping.get("max"), float("inf"))
            total_reward = np.clip(total_reward, min_reward, max_reward)

        # 创建奖励信号
        reward_signal = RewardSignal(
            reward_value=total_reward,
            reward_type=RewardType.CUSTOM,  # 综合奖励
            metadata={
                "components": reward_components,
                "total_functions": len(reward_types),
                "successful_functions": len(
                    [c for c in reward_components.values() if "error" not in c]
                ),
            },
            context=context,
        )

        # 保存奖励历史
        self._reward_history.append(reward_signal)

        # 更新统计信息
        self._update_reward_stats(total_reward)

        self._logger.debug("计算奖励完成: %.6f", total_reward)
        return reward_signal

    def _update_reward_stats(self, reward_value: float) -> None:
        """更新奖励统计信息"""
        self._reward_stats["total_rewards"] = _as_int(self._reward_stats["total_rewards"]) + 1

        if reward_value > 0:
            self._reward_stats["positive_rewards"] = (
                _as_int(self._reward_stats["positive_rewards"]) + 1
            )
        elif reward_value < 0:
            self._reward_stats["negative_rewards"] = (
                _as_int(self._reward_stats["negative_rewards"]) + 1
            )

        # 计算移动平均和方差
        n = len(self._reward_history)
        if n > 0:
            rewards = [signal.reward_value for signal in self._reward_history]
            self._reward_stats["average_reward"] = float(np.mean(rewards))
            self._reward_stats["reward_variance"] = float(np.var(rewards))

    def get_reward_function(self, name: str) -> RewardFunction | None:
        """获取奖励函数

        Args:
            name: 函数名称

        Returns:
            奖励函数实例

        """
        return self._reward_functions.get(name)

    def update_reward_weight(self, name: str, weight: float) -> bool:
        """更新奖励函数权重

        Args:
            name: 函数名称
            weight: 新权重

        Returns:
            是否更新成功

        """
        if name in self._reward_functions:
            old_weight = self._reward_weights.get(name, 1.0)
            self._reward_weights[name] = weight
            self._logger.info("更新奖励函数权重: %s, %s -> %s", name, old_weight, weight)
            return True
        return False

    def get_reward_history(
        self,
        limit: int | None = None,
        reward_type: RewardType | None = None,
    ) -> JsonRows:
        """获取奖励历史

        Args:
            limit: 限制返回数量
            reward_type: 过滤奖励类型

        Returns:
            奖励历史列表

        """
        history = self._reward_history

        # 按类型过滤
        if reward_type is not None:
            history = [signal for signal in history if signal.reward_type == reward_type]

        # 限制数量
        if limit is not None:
            history = history[-limit:]

        return [signal.to_dict() for signal in history]

    def get_reward_statistics(self) -> JsonDict:
        """获取奖励统计信息

        Returns:
            统计信息字典

        """
        stats = self._reward_stats.copy()

        if self._reward_history:
            recent_rewards = [signal.reward_value for signal in self._reward_history[-100:]]
            stats.update(
                {
                    "recent_average": float(np.mean(recent_rewards)),
                    "recent_std": float(np.std(recent_rewards)),
                    "recent_min": float(np.min(recent_rewards)),
                    "recent_max": float(np.max(recent_rewards)),
                    "total_history_length": len(self._reward_history),
                }
            )

        # 添加奖励函数信息
        stats["registered_functions"] = {
            name: {
                "weight": self._reward_weights.get(name, 1.0),
                "info": func.get_function_info(),
            }
            for name, func in self._reward_functions.items()
        }

        return stats

    def optimize_reward_weights(
        self,
        target_metric: str = "sharpe_ratio",
        optimization_window: int = 100,
    ) -> dict[str, float]:
        """优化奖励函数权重

        Args:
            target_metric: 目标优化指标
            optimization_window: 优化窗口大小

        Returns:
            优化后的权重字典

        """
        if not self._enable_adaptive_weights:
            self._logger.warning("自适应权重未启用")
            return self._reward_weights.copy()

        if len(self._reward_history) < optimization_window:
            self._logger.warning("奖励历史不足，需要至少 %s 条记录", optimization_window)
            return self._reward_weights.copy()

        # 简单的权重优化策略：基于最近表现调整权重
        recent_signals = self._reward_history[-optimization_window:]

        # 计算各组件的贡献度
        component_contributions: dict[str, list[float]] = {}
        for signal in recent_signals:
            if "components" in signal.metadata:
                for comp_name, comp_data in _component_mappings(
                    signal.metadata["components"]
                ).items():
                    if comp_name not in component_contributions:
                        component_contributions[comp_name] = []
                    component_contributions[comp_name].append(
                        _as_float(comp_data.get("weighted_reward"), 0.0)
                    )

        # 基于贡献度调整权重
        new_weights = self._reward_weights.copy()
        for comp_name, contributions in component_contributions.items():
            if comp_name in new_weights:
                avg_contribution = np.mean(contributions)
                contribution_std = np.std(contributions)

                # 如果贡献稳定且为正，增加权重；否则减少权重
                if contribution_std < abs(avg_contribution) * 0.5 and avg_contribution > 0:
                    new_weights[comp_name] *= 1.1
                else:
                    new_weights[comp_name] *= 0.9

                # 限制权重范围
                new_weights[comp_name] = np.clip(new_weights[comp_name], 0.1, 5.0)

        self._reward_weights = new_weights
        self._logger.info("优化奖励权重完成: %s", new_weights)
        return new_weights

    def clear_history(self, keep_recent: int = 0) -> int:
        """清理奖励历史

        Args:
            keep_recent: 保留最近的记录数量

        Returns:
            清理的记录数量

        """
        original_count = len(self._reward_history)

        if keep_recent > 0:
            self._reward_history = self._reward_history[-keep_recent:]
        else:
            self._reward_history.clear()

        # 重置统计信息
        if not self._reward_history:
            self._reward_stats = {
                "total_rewards": 0,
                "positive_rewards": 0,
                "negative_rewards": 0,
                "average_reward": 0.0,
                "reward_variance": 0.0,
            }
        else:
            # 重新计算统计信息
            rewards = [signal.reward_value for signal in self._reward_history]
            self._reward_stats = {
                "total_rewards": len(rewards),
                "positive_rewards": sum(1 for r in rewards if r > 0),
                "negative_rewards": sum(1 for r in rewards if r < 0),
                "average_reward": float(np.mean(rewards)),
                "reward_variance": float(np.var(rewards)),
            }

        cleared_count = original_count - len(self._reward_history)
        self._logger.info("清理奖励历史: %s 条记录", cleared_count)
        return cleared_count

    # ========== UnifiedBaseManager 抽象方法实现 ==========

    def _initialize_impl(self) -> None:
        """具体初始化实现"""
        self._initialize()

    def _start_impl(self) -> None:
        """具体启动实现"""
        pass

    def _stop_impl(self) -> None:
        """具体停止实现"""
        pass

    def _post_stop(self) -> None:
        """停止后处理"""
        pass

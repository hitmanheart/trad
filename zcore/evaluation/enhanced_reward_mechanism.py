"""增强版奖励机制

兼容现有RewardMechanism接口，同时集成新的奖励函数抽象层。
提供向后兼容性和更强大的功能。
"""

import logging
from collections.abc import Callable as CallableABC

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    JsonDict,
    RewardCalculationContext,
)
from share.types.business_types import TraderType

from .reward_factory import RewardFunctionFactory
from .reward_registry import RewardFunctionRegistry

logger = logging.getLogger(__name__)

ENHANCED_REWARD_LEGACY_CALCULATION_EXCEPTIONS = (
    TypeError,
    ValueError,
    KeyError,
    IndexError,
    AttributeError,
    RuntimeError,
)


class EnhancedRewardMechanism:
    """增强版奖励机制

    兼容现有RewardMechanism接口，同时提供新的奖励函数抽象层功能。
    支持传统的函数式奖励和新的面向对象奖励函数。
    """

    def __init__(self, trader_type: TraderType | None = None) -> None:
        # 传统奖励函数支持（向后兼容）
        self.reward_functions: list[CallableABC] = []
        self.weights: list[float] = []
        self.base_weights: list[float] = []
        self.market_environment: dict | None = None

        # 新的奖励函数抽象层
        self.trader_type = trader_type
        self.registry: RewardFunctionRegistry | None = None
        self._use_new_system = False

        # 混合模式配置
        self._legacy_weight = 0.5  # 传统系统权重
        self._new_system_weight = 0.5  # 新系统权重

    # ========== 传统接口兼容性 ==========

    def add_reward_function(self, func: CallableABC, weight: float = 1.0) -> None:
        """添加传统奖励函数（向后兼容）"""
        if weight < 0:
            raise ValueError("Weight must be non-negative")

        self.reward_functions.append(func)
        self.weights.append(weight)
        self.base_weights.append(weight)
        logger.info("Added legacy reward function: %s with weight %s", func.__name__, weight)

    def set_market_environment(self, environment: dict) -> None:
        """设置市场环境并调整权重（向后兼容）"""
        self.market_environment = environment
        self._adjust_weights_based_on_environment()

    def _adjust_weights_based_on_environment(self):
        """基于市场环境动态调整权重（向后兼容）"""
        if not self.market_environment:
            return

        trend_strength = self.market_environment.get("trend_strength", 0.5)
        volatility = self.market_environment.get("volatility", 0.5)
        liquidity = self.market_environment.get("liquidity", 0.5)

        for i, func in enumerate(self.reward_functions):
            func_name = func.__name__
            if "return" in func_name:
                self.weights[i] = self.base_weights[i] * (1 + trend_strength)
            elif "sharpe" in func_name:
                self.weights[i] = self.base_weights[i] * (1 + volatility)
            elif "drawdown" in func_name:
                self.weights[i] = self.base_weights[i] * (1 + (1 - liquidity))

        # 归一化权重
        total_weight = sum(self.weights)
        if total_weight > 0:
            self.weights = [w / total_weight for w in self.weights]

    def calculate_reward(self, *args, **kwargs) -> float:
        """计算组合奖励（向后兼容）"""
        if self._use_new_system and self.registry:
            return self._calculate_new_system_reward(*args, **kwargs)
        return self._calculate_legacy_reward(*args, **kwargs)

    def _calculate_legacy_reward(self, *args, **kwargs) -> float:
        """计算传统奖励"""
        total_reward = 0.0
        for i, func in enumerate(self.reward_functions):
            try:
                reward = func(*args, **kwargs)
                total_reward += self.weights[i] * reward
            except ENHANCED_REWARD_LEGACY_CALCULATION_EXCEPTIONS as e:
                logger.error("Error calculating legacy reward for %s: %s", func.__name__, e)
        return total_reward

    def calculate_total_reward(self, metrics: dict) -> float:
        """基于指标字典计算总奖励值（向后兼容）"""
        if self._use_new_system and self.registry:
            return self._calculate_new_system_total_reward(metrics)
        return self._calculate_legacy_total_reward(metrics)

    def _calculate_legacy_total_reward(self, metrics: dict) -> float:
        """传统方式计算总奖励"""
        total_reward = 0.0
        for i, func in enumerate(self.reward_functions):
            try:
                func_name = func.__name__
                reward = 0.0

                if ("risk_adjusted_return" in func_name and "returns" in metrics) or (
                    "sharpe_ratio" in func_name and "returns" in metrics
                ):
                    reward = func(metrics["returns"])
                elif "max_drawdown" in func_name and "max_drawdown" in metrics:
                    reward = func(metrics["max_drawdown"])
                elif (
                    "win_rate" in func_name
                    and "win_trades" in metrics
                    and "total_trades" in metrics
                ):
                    reward = func(metrics["win_trades"], metrics["total_trades"])
                elif (
                    "profit_factor" in func_name
                    and "total_profit" in metrics
                    and "total_loss" in metrics
                ):
                    reward = func(metrics["total_profit"], metrics["total_loss"])
                else:
                    continue

                total_reward += self.weights[i] * reward
            except ENHANCED_REWARD_LEGACY_CALCULATION_EXCEPTIONS as e:
                logger.error("Error calculating legacy total reward for %s: %s", func.__name__, e)

        return total_reward

    # ========== 新系统接口 ==========

    def enable_new_system(
        self,
        preset: str = "balanced",
        trader_type: TraderType | None = None,
    ) -> None:
        """启用新的奖励函数系统"""
        if trader_type:
            self.trader_type = trader_type

        if self.trader_type:
            self.registry = RewardFunctionFactory.create_trader_type_registry(
                self.trader_type,
                preset,
            )
        else:
            self.registry = RewardFunctionFactory.create_registry_with_preset(preset)

        self._use_new_system = True
        logger.info(
            "Enabled new reward system with preset '%s' for trader type %s",
            preset,
            self.trader_type,
        )

    def set_custom_registry(self, registry: RewardFunctionRegistry) -> None:
        """设置自定义奖励函数注册表"""
        self.registry = registry
        self._use_new_system = True
        logger.info("Set custom reward function registry")

    def add_new_reward_function(
        self,
        function: IRewardFunction,
        weight: float = 1.0,
        trader_types: list[TraderType] | None = None,
    ) -> None:
        """添加新的奖励函数"""
        if not self.registry:
            self.enable_new_system()
        registry = self.registry
        if registry is None:
            logger.warning("Reward registry is not available, skip registering function")
            return

        from share.contracts.reward_function_contracts import RewardFunctionConfig

        config = RewardFunctionConfig(
            name=function.get_name(),
            function_type=function.get_type(),
            weight=weight,
            trader_types=trader_types,
        )

        registry.register(config, function)
        logger.info("Added new reward function: %s with weight %s", function.get_name(), weight)

    def register_reward_function(self, function: IRewardFunction) -> None:
        """注册奖励函数（新接口，兼容测试代码）"""
        self.add_new_reward_function(function)

    def _calculate_new_system_reward(self, *args, **kwargs) -> float:
        """使用新系统计算奖励"""
        # 尝试从参数中构建RewardCalculationContext
        context = self._build_context_from_args(*args, **kwargs)
        if context:
            registry = self.registry
            if registry is not None:
                return registry.calculate_aggregated_reward(context)
        logger.warning("Could not build context from arguments, falling back to legacy system")
        return self._calculate_legacy_reward(*args, **kwargs)

    def _calculate_new_system_total_reward(self, metrics: dict) -> float:
        """使用新系统计算总奖励"""
        if not self.trader_type:
            logger.warning("No trader type set, using STABLE as default")
            trader_type = TraderType.STABLE
        else:
            trader_type = self.trader_type

        context = RewardCalculationContext(
            trader_type=trader_type,
            performance_metrics=metrics,
            historical_data={},
        )

        registry = self.registry
        if registry is None:
            logger.warning("Reward registry is not available, fallback to legacy reward")
            return self._calculate_legacy_total_reward(metrics)
        return registry.calculate_aggregated_reward(context)

    def _build_context_from_args(self, *args, **kwargs) -> RewardCalculationContext | None:
        """从参数构建奖励计算上下文"""
        try:
            # 尝试从kwargs中提取信息
            if "metrics" in kwargs:
                metrics = kwargs["metrics"]
            elif len(args) > 0 and isinstance(args[0], dict):
                metrics = args[0]
            else:
                return None

            trader_type = self.trader_type or TraderType.STABLE

            return RewardCalculationContext(
                trader_type=trader_type,
                performance_metrics=metrics,
                historical_data=kwargs.get("historical_data", {}),
            )
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error building context from args: %s", e)
            return None

    # ========== 混合模式 ==========

    def enable_hybrid_mode(
        self,
        legacy_weight: float = 0.5,
        new_system_weight: float = 0.5,
    ) -> None:
        """启用混合模式，同时使用传统和新系统"""
        if abs(legacy_weight + new_system_weight - 1.0) > 1e-6:
            raise ValueError("Legacy and new system weights must sum to 1.0")

        self._legacy_weight = legacy_weight
        self._new_system_weight = new_system_weight

        if not self.registry:
            self.enable_new_system()

        logger.info("Enabled hybrid mode: legacy=%s, new=%s", legacy_weight, new_system_weight)

    def calculate_hybrid_reward(self, metrics: dict) -> float:
        """计算混合奖励"""
        legacy_reward = self._calculate_legacy_total_reward(metrics)
        new_reward = self._calculate_new_system_total_reward(metrics)

        hybrid_reward = self._legacy_weight * legacy_reward + self._new_system_weight * new_reward

        logger.debug(
            "Hybrid reward: legacy=%.4f, new=%.4f, hybrid=%.4f",
            legacy_reward,
            new_reward,
            hybrid_reward,
        )

        return hybrid_reward

    # ========== 配置和管理 ==========

    def get_reward_breakdown(self, metrics: dict) -> JsonDict:
        """获取奖励分解详情"""
        legacy_functions: list[JsonDict] = []
        legacy_system: JsonDict = {
            "enabled": len(self.reward_functions) > 0,
            "functions": legacy_functions,
            "total_reward": 0.0,
        }
        new_system_functions: dict[str, JsonDict] = {}
        new_system: JsonDict = {
            "enabled": self._use_new_system and self.registry is not None,
            "functions": new_system_functions,
            "total_reward": 0.0,
        }
        breakdown: JsonDict = {
            "total_reward": 0.0,
            "legacy_system": legacy_system,
            "new_system": new_system,
        }

        # 传统系统分解
        if self.reward_functions:
            legacy_total = 0.0
            for i, func in enumerate(self.reward_functions):
                try:
                    # 简化的奖励计算用于分解
                    reward = 0.0  # 实际实现中需要调用具体函数
                    weighted_reward = self.weights[i] * reward
                    legacy_total += weighted_reward

                    legacy_functions.append(
                        {
                            "name": func.__name__,
                            "weight": self.weights[i],
                            "reward": reward,
                            "weighted_reward": weighted_reward,
                        },
                    )
                except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
                    logger.error("Error in legacy breakdown for %s: %s", func.__name__, e)

            legacy_system["total_reward"] = legacy_total

        # 新系统分解
        registry = self.registry
        if self._use_new_system and registry is not None:
            trader_type = self.trader_type or TraderType.STABLE
            context = RewardCalculationContext(
                trader_type=trader_type,
                performance_metrics=metrics,
                historical_data={},
            )

            results = registry.calculate_total_reward(context)
            new_system_functions.update(
                {
                    name: {
                    "value": result.value,
                    "weight": result.weight,
                    "weighted_value": result.weighted_value,
                    "metadata": result.metadata,
                    }
                    for name, result in results.items()
                }
            )
            new_system["total_reward"] = registry.calculate_aggregated_reward(context)

        # 计算总奖励
        if self._use_new_system:
            breakdown["total_reward"] = new_system["total_reward"]
        else:
            breakdown["total_reward"] = legacy_system["total_reward"]

        return breakdown

    def get_configuration(self) -> JsonDict:
        """获取当前配置"""
        config: JsonDict = {
            "trader_type": self.trader_type.value if self.trader_type else None,
            "use_new_system": self._use_new_system,
            "legacy_functions_count": len(self.reward_functions),
            "new_system_enabled": self.registry is not None,
            "hybrid_mode": {
                "legacy_weight": self._legacy_weight,
                "new_system_weight": self._new_system_weight,
            },
        }

        if self.registry:
            config["registry_stats"] = self.registry.get_registry_stats()

        return config

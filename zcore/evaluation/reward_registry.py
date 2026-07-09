"""奖励函数注册表实现

管理奖励函数的注册、查找和调用。
支持按交易者类型筛选和权重配置。
"""

import logging
from collections import defaultdict
from collections.abc import Mapping

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    IRewardFunctionRegistry,
    JsonDict,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardResult,
)
from share.types.business_types import TraderType

logger = logging.getLogger(__name__)

REWARD_REGISTRY_CALCULATION_EXCEPTIONS = (
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


class RewardFunctionRegistry(IRewardFunctionRegistry):
    """奖励函数注册表实现"""

    def __init__(self) -> None:
        self._functions: dict[str, IRewardFunction] = {}
        self._configs: dict[str, RewardFunctionConfig] = {}
        self._trader_type_index: dict[TraderType, set[str]] = defaultdict(set)

    def register(self, config: RewardFunctionConfig, function: IRewardFunction) -> None:
        """注册奖励函数"""
        if not isinstance(config, RewardFunctionConfig):
            raise TypeError("config must be RewardFunctionConfig instance")

        if not isinstance(function, IRewardFunction):
            raise TypeError("function must implement IRewardFunction")

        if config.name != function.get_name():
            raise ValueError(
                f"Config name '{config.name}' doesn't match function name '{function.get_name()}'",
            )

        # 检查权重有效性
        if config.weight < 0:
            raise ValueError(f"Weight must be non-negative, got {config.weight}")

        # 注册函数和配置
        self._functions[config.name] = function
        self._configs[config.name] = config

        # 更新交易者类型索引
        if config.trader_types is None:
            # 适用于所有交易者类型
            for trader_type in TraderType:
                self._trader_type_index[trader_type].add(config.name)
        else:
            # 仅适用于指定的交易者类型
            for trader_type in config.trader_types:
                self._trader_type_index[trader_type].add(config.name)

        logger.info(
            "Registered reward function: %s (type: %s, weight: %s)",
            config.name,
            function.get_type(),
            config.weight,
        )

    def unregister(self, name: str) -> bool:
        """注销奖励函数"""
        if name not in self._functions:
            return False

        # 从索引中移除
        for trader_type_set in self._trader_type_index.values():
            trader_type_set.discard(name)

        # 移除函数和配置
        del self._functions[name]
        del self._configs[name]

        logger.info("Unregistered reward function: %s", name)
        return True

    def get_function(self, name: str) -> IRewardFunction | None:
        """获取奖励函数"""
        return self._functions.get(name)

    def get_config(self, name: str) -> RewardFunctionConfig | None:
        """获取奖励函数配置"""
        return self._configs.get(name)

    def get_functions_for_trader_type(self, trader_type: TraderType) -> list[IRewardFunction]:
        """获取适用于指定交易者类型的奖励函数"""
        function_names = self._trader_type_index.get(trader_type, set())
        functions = []

        for name in function_names:
            config = self._configs.get(name)
            if config and config.enabled:
                function = self._functions.get(name)
                if function:
                    functions.append(function)

        return functions

    def get_enabled_functions(self) -> list[IRewardFunction]:
        """获取所有启用的奖励函数"""
        functions = []
        for name, config in self._configs.items():
            if config.enabled:
                function = self._functions.get(name)
                if function:
                    functions.append(function)
        return functions

    def calculate_total_reward(self, context: RewardCalculationContext) -> dict[str, RewardResult]:
        """计算总奖励"""
        if not isinstance(context, RewardCalculationContext):
            raise TypeError("context must be RewardCalculationContext instance")

        results = {}
        applicable_functions = self.get_functions_for_trader_type(context.trader_type)

        for function in applicable_functions:
            try:
                config = self._configs[function.get_name()]

                # 计算奖励值
                reward_value = function.calculate(context)

                # 应用权重
                weighted_value = reward_value * config.weight

                # 创建结果对象
                result = RewardResult(
                    value=reward_value,
                    function_name=function.get_name(),
                    weight=config.weight,
                    weighted_value=weighted_value,
                    metadata={
                        "function_type": function.get_type().value,
                        "trader_type": context.trader_type.value,
                        "parameters": dict(config.parameters or {}),
                    },
                )

                results[function.get_name()] = result

            except REWARD_REGISTRY_CALCULATION_EXCEPTIONS as e:
                logger.error("Error calculating reward for %s: %s", function.get_name(), e)
                # 创建错误结果
                results[function.get_name()] = RewardResult(
                    value=0.0,
                    function_name=function.get_name(),
                    weight=config.weight,
                    weighted_value=0.0,
                    metadata={"error": str(e)},
                )

        return results

    def calculate_aggregated_reward(self, context: RewardCalculationContext) -> float:
        """计算聚合奖励值"""
        results = self.calculate_total_reward(context)

        if not results:
            return 0.0

        # 计算加权平均
        total_weighted_value = sum(
            result.weighted_value if result.weighted_value is not None else 0.0
            for result in results.values()
        )
        total_weight = sum(result.weight for result in results.values())

        if total_weight <= 0:
            return 0.0

        return total_weighted_value / total_weight

    def update_weights(self, weight_updates: dict[str, float]) -> None:
        """批量更新权重"""
        for name, new_weight in weight_updates.items():
            if name in self._configs:
                if new_weight < 0:
                    raise ValueError(f"Weight must be non-negative for {name}, got {new_weight}")

                old_weight = self._configs[name].weight
                self._configs[name].weight = new_weight

                logger.info("Updated weight for %s: %s -> %s", name, old_weight, new_weight)
            else:
                logger.warning("Function %s not found for weight update", name)

    def enable_function(self, name: str) -> bool:
        """启用奖励函数"""
        if name in self._configs:
            self._configs[name].enabled = True
            logger.info("Enabled reward function: %s", name)
            return True
        return False

    def disable_function(self, name: str) -> bool:
        """禁用奖励函数"""
        if name in self._configs:
            self._configs[name].enabled = False
            logger.info("Disabled reward function: %s", name)
            return True
        return False

    def get_registry_stats(self) -> JsonDict:
        """获取注册表统计信息"""
        total_functions = len(self._functions)
        enabled_functions = sum(1 for config in self._configs.values() if config.enabled)

        trader_type_counts: dict[str, int] = {}
        for trader_type in TraderType:
            trader_type_counts[trader_type.value] = len(self._trader_type_index[trader_type])

        return {
            "total_functions": total_functions,
            "enabled_functions": enabled_functions,
            "disabled_functions": total_functions - enabled_functions,
            "trader_type_distribution": trader_type_counts,
            "function_names": list(self._functions.keys()),
        }

    def list_functions(self) -> list[str]:
        """列出所有已注册的奖励函数名称"""
        return list(self._functions.keys())

    def calculate_rewards(self, data: Mapping[str, object]) -> dict[str, RewardResult]:
        """计算奖励（兼容性方法）"""
        # 将数据字典转换为RewardCalculationContext
        # 处理旧格式数据（returns, prices, volumes等直接字段）
        raw_performance_metrics = data.get("performance_metrics", {})
        performance_metrics = dict(raw_performance_metrics) if isinstance(raw_performance_metrics, Mapping) else {}
        raw_historical_data = data.get("historical_data", {})
        historical_data = dict(raw_historical_data) if isinstance(raw_historical_data, Mapping) else {}

        # 如果存在直接的returns、prices等字段，将其移到historical_data中
        if "returns" in data:
            historical_data["returns"] = data["returns"]
        if "prices" in data:
            historical_data["prices"] = data["prices"]
        if "volumes" in data:
            historical_data["volumes"] = data["volumes"]
        if "risk_free_rate" in data:
            performance_metrics["risk_free_rate"] = data["risk_free_rate"]

        # 构建metadata
        raw_metadata = data.get("metadata", {})
        metadata = dict(raw_metadata) if isinstance(raw_metadata, Mapping) else {}
        if "symbol" in data:
            metadata["symbol"] = data["symbol"]
        if "period" in data:
            metadata["period"] = data["period"]

        trader_type = data["trader_type"]
        if not isinstance(trader_type, TraderType):
            raise TypeError("trader_type must be TraderType")

        context = RewardCalculationContext(
            trader_type=trader_type,
            performance_metrics=performance_metrics,
            historical_data=historical_data,
            metadata=metadata,
        )
        return self.calculate_total_reward(context)

    def clear(self) -> None:
        """清空注册表"""
        self._functions.clear()
        self._configs.clear()
        self._trader_type_index.clear()
        logger.info("Cleared reward function registry")

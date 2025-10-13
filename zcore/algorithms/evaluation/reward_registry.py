"""奖励函数注册表模块

管理奖励函数的注册、查找和计算功能
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class RewardFunctionRegistry:
    """奖励函数注册表"""

    def __init__(self):
        self._functions: dict[str, Any] = {}
        self._configs: dict[str, Any] = {}
        # 使用字符串代替TraderType枚举
        self._trader_type_index: dict[str, set[str]] = {
            "CONSERVATIVE": set(),
            "BALANCED": set(),
            "AGGRESSIVE": set(),
        }

    def register(
        self, config: Any, function: Any,
    ) -> None:
        """注册奖励函数

        Args:
            config: 函数配置
            function: 函数实例

        Raises:
            ValueError: 如果函数已存在或配置无效

        """
        # 安全检查config和function
        if not hasattr(config, "name"):
            raise TypeError("config must have name attribute")
        if not hasattr(function, "get_name"):
            raise TypeError("function must have get_name method")
        if config.name in self._functions:
            raise ValueError(f"Function {config.name} already registered")

        # 验证函数名称匹配
        if function.get_name() != config.name:
            raise ValueError(
                f"Function name mismatch: "
                f"config.name={config.name}, function.get_name()={function.get_name()}",
            )

        # 注册函数
        self._functions[config.name] = function
        self._configs[config.name] = config

        # 更新交易者类型索引
        trader_types = getattr(config, "trader_types", None)
        if trader_types:
            for trader_type in trader_types:
                # 安全访问trader_type的value属性
                trader_type_value = getattr(trader_type, "value", trader_type)
                if trader_type_value in self._trader_type_index:
                    self._trader_type_index[trader_type_value].add(config.name)
        else:
            # 如果没有指定交易者类型,则适用于所有类型
            for trader_type_value in self._trader_type_index.keys():
                self._trader_type_index[trader_type_value].add(config.name)

        logger.info(
            f"Registered reward function: {config.name} "
            f"(type: {getattr(function, 'get_type', lambda: 'unknown')()}, "
            f"weight: {getattr(config, 'weight', 1.0)})",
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
        logger.info(f"Unregistered reward function: {name}")
        return True

    def get_function(self, name: str) -> Any | None:
        """获取奖励函数"""
        return self._functions.get(name)

    def get_config(self, name: str) -> Any | None:
        """获取奖励函数配置"""
        return self._configs.get(name)

    def get_functions_for_trader_type(self, trader_type: str) -> list:
        """获取适用于指定交易者类型的奖励函数"""
        # 安全访问trader_type的value属性
        trader_type_value = getattr(trader_type, "value", trader_type)
        function_names = self._trader_type_index.get(trader_type_value, set())
        functions = []
        for name in function_names:
            config = self._configs.get(name)
            # 安全访问config的enabled属性
            config_enabled = getattr(config, "enabled", True) if config else True
            if config_enabled:
                function = self._functions.get(name)
                if function:
                    functions.append(function)
        return functions

    def get_enabled_functions(self) -> list:
        """获取已启用的奖励函数"""
        functions = []
        for name, config in self._configs.items():
            # 安全访问config的enabled属性
            config_enabled = getattr(config, "enabled", True)
            if config_enabled:
                function = self._functions.get(name)
                if function:
                    functions.append(function)
        return functions

    def calculate_total_reward(self, context: Any) -> dict[str, Any]:
        """计算总奖励"""
        results = {}
        # 安全访问context的trader_type属性
        trader_type = getattr(context, "trader_type", "BALANCED")
        trader_type_value = getattr(trader_type, "value", trader_type)
        applicable_functions = self.get_functions_for_trader_type(trader_type_value)
        for function in applicable_functions:
            try:
                # 安全访问function的get_name方法
                function_name = function.get_name() if hasattr(function, "get_name") else "unknown"
                config = self._configs.get(function_name)
                # 计算奖励值
                reward_value = (
                    function.calculate(context)
                    if hasattr(function, "calculate")
                    else 0.0
                )
                # 安全访问config的weight属性
                weight = getattr(config, "weight", 1.0) if config else 1.0
                # 应用权重
                weighted_value = reward_value * weight
                # 构建结果对象
                result = {
                    "value": reward_value,
                    "function_name": function_name,
                    "weight": weight,
                    "weighted_value": weighted_value,
                    "metadata": {
                        "function_type": (
                            getattr(function, "get_type", lambda: "unknown")()
                            if hasattr(function, "get_type")
                            else "unknown"
                        ),
                        "trader_type": trader_type_value,
                        "parameters": getattr(config, "parameters", {}).copy() if config else {},
                    },
                }
                results[function_name] = result
            except Exception as e:
                logger.error(f"Error calculating reward for function: {e}")
                # 获取配置用于错误结果
                function_name = function.get_name() if hasattr(function, "get_name") else "unknown"
                config = self._configs.get(function_name)
                weight = getattr(config, "weight", 1.0) if config else 1.0
                # 构建错误结果
                results[function_name] = {
                    "value": 0.0,
                    "function_name": function_name,
                    "weight": weight,
                    "weighted_value": 0.0,
                    "metadata": {"error": str(e)},
                }
        return results

    def calculate_aggregated_reward(self, context: Any) -> float:
        """计算聚合奖励"""
        results = self.calculate_total_reward(context)
        if not results:
            return 0.0

        # 计算加权平均
        total_weighted_value = sum(result.get("weighted_value", 0.0) for result in results.values())
        total_weight = sum(result.get("weight", 1.0) for result in results.values())
        if total_weight <= 0:
            return 0.0
        return total_weighted_value / total_weight

    def update_weights(self, weight_updates: dict[str, float]) -> None:
        """批量更新权重"""
        for name, new_weight in weight_updates.items():
            if name in self._configs:
                if new_weight < 0:
                    raise ValueError(f"Weight must be non-negative for {name}, got {new_weight}")
                config = self._configs[name]
                old_weight = getattr(config, "weight", 1.0)
                config.weight = new_weight
                logger.info(f"Updated weight for {name}: {old_weight} -> {new_weight}")
            else:
                logger.warning(f"Function {name} not found for weight update")

    def enable_function(self, name: str) -> bool:
        """启用奖励函数"""
        if name in self._configs:
            config = self._configs[name]
            config.enabled = True
            logger.info(f"Enabled reward function: {name}")
            return True
        return False

    def disable_function(self, name: str) -> bool:
        """禁用奖励函数"""
        if name in self._configs:
            config = self._configs[name]
            config.enabled = False
            logger.info(f"Disabled reward function: {name}")
            return True
        return False

    def get_registry_stats(self) -> dict[str, Any]:
        """获取注册表统计信息"""
        total_functions = len(self._functions)
        enabled_count = 0
        for config in self._configs.values():
            if getattr(config, "enabled", True):
                enabled_count += 1
        disabled_functions = total_functions - enabled_count
        trader_type_counts = {}
        for trader_type_value, trader_type_set in self._trader_type_index.items():
            trader_type_counts[trader_type_value] = len(trader_type_set)
        return {
            "total_functions": total_functions,
            "enabled_functions": enabled_count,
            "disabled_functions": disabled_functions,
            "trader_type_distribution": trader_type_counts,
            "function_names": list(self._functions.keys()),
        }

    def list_functions(self) -> list[str]:
        """列出所有已注册的函数名称"""
        return list(self._functions.keys())

    def calculate_rewards(self, data: dict) -> dict[str, Any]:
        """计算奖励(兼容方法)"""
        # 将数据字典转换为RewardCalculationContext
        # 处理格式数据(returns, prices, volumes等直接字段)
        performance_metrics = data.get("performance_metrics", {})
        historical_data = data.get("historical_data", {})

        # 如果存在直接returns、prices等字段,将其移到historical_data中
        if "returns" in data:
            historical_data["returns"] = data["returns"]
        if "prices" in data:
            historical_data["prices"] = data["prices"]
        if "volumes" in data:
            historical_data["volumes"] = data["volumes"]
        if "risk_free_rate" in data:
            historical_data["risk_free_rate"] = data["risk_free_rate"]

        # 构建metadata
        metadata = data.get("metadata", {})
        if "symbol" in data:
            metadata["symbol"] = data["symbol"]
        if "period" in data:
            metadata["period"] = data["period"]

        # 创建简单的上下文字典
        context = {
            "trader_type": data.get("trader_type", "BALANCED"),
            "performance_metrics": performance_metrics,
            "historical_data": historical_data,
            "metadata": metadata,
        }
        return self.calculate_total_reward(context)

    def clear(self) -> None:
        """清空注册表"""
        self._functions.clear()
        self._configs.clear()
        # 重新初始化交易者类型索引
        self._trader_type_index = {
            "CONSERVATIVE": set(),
            "BALANCED": set(),
            "AGGRESSIVE": set(),
        }
        logger.info("Cleared reward function registry")

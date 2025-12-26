"""奖励函数工厂模块

提供奖励函数的创建和管理功能
"""

import logging
from typing import Any, cast

logger = logging.getLogger(__name__)


class RewardFunctionFactory:
    """奖励函数工厂"""

    # 预定义的奖励函数类映射
    _FUNCTION_CLASSES: dict[str, Any] = {}

    # 默认配置
    _DEFAULT_CONFIGS = {
        "conservative": {
            "sharpe_ratio": {"weight": 0.3, "parameters": {"risk_free_rate": 0.02}},
            "max_drawdown_penalty": {
                "weight": 0.4,
                "parameters": {"max_acceptable_drawdown": 0.15},
            },
            "volatility_penalty": {"weight": 0.3, "parameters": {"target_volatility": 0.12}},
        },
        "balanced": {
            "sharpe_ratio": {"weight": 0.25, "parameters": {"risk_free_rate": 0.02}},
            "max_drawdown_penalty": {
                "weight": 0.25,
                "parameters": {"max_acceptable_drawdown": 0.2},
            },
            "risk_adjusted_return": {"weight": 0.25, "parameters": {"risk_penalty_factor": 0.5}},
            "profit_factor": {"weight": 0.25, "parameters": {}},
        },
        "aggressive": {
            "risk_adjusted_return": {"weight": 0.4, "parameters": {"risk_penalty_factor": 0.3}},
            "profit_factor": {"weight": 0.3, "parameters": {}},
            "win_rate": {"weight": 0.3, "parameters": {}},
        },
    }

    def _create_instance(
        self,
        function_type: str,
        parameters: dict[str, Any] | None = None,
        **kwargs,
    ) -> Any:
        """创建奖励函数实例

        Args:
            function_type: 奖励函数类型
            parameters: 函数参数
            **kwargs: 其他参数

        Returns:
            奖励函数实例

        """
        # 安全访问_FUNCTION_CLASSES
        if hasattr(self, "_FUNCTION_CLASSES") and function_type not in self._FUNCTION_CLASSES:
            raise ValueError(f"不支持的奖励函数类型: {function_type}")

        # 安全访问function_class
        function_class = (
            self._FUNCTION_CLASSES.get(function_type)
            if hasattr(self, "_FUNCTION_CLASSES")
            else None
        )
        if function_class is None:
            raise ValueError(f"无法创建奖励函数类型: {function_type}")

        # 根据不同函数类型传递参数
        if parameters:
            return function_class(**parameters)
        return function_class()

    def create_reward_function(self, config: Any) -> Any:
        """根据配置创建奖励函数实例"""
        # 安全访问config的属性
        function_type = getattr(config, "function_type", "UNKNOWN")
        parameters = getattr(config, "parameters", None)
        # 确保function_type不为None
        if function_type is None:
            function_type = "UNKNOWN"
        return self.create(function_type=function_type, parameters=parameters)

    def create_trader_type_rewards(self, trader_type: str) -> list:
        """为特定交易者类型创建奖励函数列表"""
        rewards = []
        # 创建基础奖励函数
        try:
            base_functions = [
                self.create("SHARPE_RATIO", {"risk_free_rate": 0.02}),
                self.create("MAX_DRAWDOWN", {"max_acceptable_drawdown": 0.2}),
                self.create("VOLATILITY_PENALTY", {"penalty_factor": 0.5}),
            ]
            # 添加交易者类型特定的奖励函数
            specific_function = self.create_trader_specific_function(trader_type)
            rewards.extend(base_functions)
            rewards.append(specific_function)
        except Exception as e:
            logger.error(f"创建交易者类型奖励函数失败: {e}")
        return rewards

    def create_preset_registry(
        self,
        trader_types: list | None = None,
    ) -> Any:
        """创建预设注册表"""
        try:
            registry = self.create_registry_with_preset("balanced")
            if trader_types:
                # 为指定的交易者类型添加特定函数
                for trader_type in trader_types:
                    specific_function = self.create_trader_specific_function(trader_type)
                    specific_config = self.create_config(
                        name=f"{getattr(trader_type, 'value', trader_type)}_specific",
                        function_type="CUSTOM",
                        weight=0.2,
                        trader_types=[trader_type],
                    )
                    # 安全调用registry方法
                    if isinstance(registry, dict) and "register" in registry:
                        registry["register"](specific_config, specific_function)
            return registry
        except Exception as e:
            logger.error(f"创建预设注册表失败: {e}")
            return None

    def create_function(
        self,
        function_type: str,
        parameters: dict[str, Any] | None = None,
    ) -> Any:
        """创建奖励函数实例"""
        return self.create(function_type=function_type, parameters=parameters)

    def create_trader_specific_function(self, trader_type: str) -> Any:
        """创建交易者类型特定的奖励函数"""
        # 安全创建TraderTypeSpecificReward实例
        try:
            # 返回一个简单的对象模拟TraderTypeSpecificReward
            return {
                "type": "TraderTypeSpecificReward",
                "trader_type": trader_type,
                "get_name": lambda: f"trader_specific_{trader_type}",
            }
        except Exception:
            return {
                "type": "TraderTypeSpecificReward",
                "trader_type": trader_type,
                "get_name": lambda: "trader_specific",
            }

    def create_config(
        self,
        name: str,
        function_type: str,
        weight: float = 1.0,
        parameters: dict[str, Any] | None = None,
        trader_types: list | None = None,
        enabled: bool = True,
    ) -> dict:
        """创建奖励函数配置"""
        return {
            "name": name,
            "function_type": function_type,
            "weight": weight,
            "parameters": parameters or {},
            "enabled": enabled,
            "trader_types": trader_types,
        }

    def create_registry_with_preset(self, preset_name: str) -> Any:
        """使用预设配置创建注册表"""
        if preset_name not in self._DEFAULT_CONFIGS:
            raise ValueError(f"Unknown preset: {preset_name}")

        preset_config = self._DEFAULT_CONFIGS[preset_name]
        # 创建简单的注册表对象
        registry: dict[str, Any] = {"functions": {}, "configs": {}, "register": self._registry_register}

        for func_name, func_config in preset_config.items():
            try:
                # 推断函数类型
                function_type = self._infer_function_type(func_name)
                # 创建配置
                weight_val = float(cast(float, func_config.get("weight", 1.0)))
                parameters_val = func_config.get("parameters")
                if not isinstance(parameters_val, dict):
                    parameters_val = {}
                config = self.create_config(
                    name=func_name,
                    function_type=function_type,
                    weight=weight_val,
                    parameters=parameters_val,
                    enabled=bool(func_config.get("enabled", True)),
                )
                # 创建函数实例
                function = self.create_function(function_type, config["parameters"])
                # 注册到注册表
                if isinstance(registry, dict) and "configs" in registry and "functions" in registry:
                    registry["configs"][func_name] = config
                    registry["functions"][func_name] = function
            except Exception as e:
                logger.error(f"Failed to create function {func_name}: {e}")
        return registry

    def _registry_register(self, config: dict, function: Any) -> None:
        """注册表注册方法"""
        # 这是一个简化的注册方法

    def create_trader_type_registry(
        self,
        trader_type: str,
        base_preset: str = "balanced",
    ) -> Any:
        """为特定交易者类型创建优化的注册表"""
        try:
            registry = self.create_registry_with_preset(base_preset)
            # 添加交易者类型特定的奖励函数
            specific_function = self.create_trader_specific_function(trader_type)
            specific_config = self.create_config(
                name=getattr(specific_function, "get_name", lambda: "trader_specific")(),
                function_type="CUSTOM",
                weight=0.3,  # 给特定函数较高权重
                trader_types=[trader_type],
            )
            # 安全注册
            if isinstance(registry, dict) and "configs" in registry and "functions" in registry:
                registry["configs"]["specific"] = specific_config
                registry["functions"]["specific"] = specific_function
            # 根据交易者类型调整权重
            weight_adjustments = self._get_trader_type_adjustments(trader_type)
            # 简化权重更新逻辑
            if weight_adjustments and isinstance(registry, dict):
                registry["weight_adjustments"] = weight_adjustments
            return registry
        except Exception as e:
            logger.error(f"创建交易者类型注册表失败: {e}")
            return None

    def create_custom_registry(
        self,
        function_configs: list[dict[str, Any]],
    ) -> Any:
        """使用自定义配置创建注册表"""
        # 创建简单的注册表对象
        registry: dict[str, Any] = {"functions": {}, "configs": {}, "register": self._registry_register}
        for config_data in function_configs:
            try:
                # 解析配置
                function_type = config_data["function_type"]
                raw_weight = config_data.get("weight", 1.0)
                try:
                    weight = float(raw_weight)
                except Exception:
                    weight = 1.0
                parameters = config_data.get("parameters", {})
                if not isinstance(parameters, dict):
                    parameters = {}
                name = config_data.get("name", function_type)
                # 创建配置
                config = self.create_config(
                    name=name,
                    function_type=function_type,
                    weight=weight,
                    parameters=parameters,
                )
                # 创建函数实例
                function = self.create_function(function_type, parameters)
                # 注册到注册表
                if isinstance(registry, dict) and "configs" in registry and "functions" in registry:
                    registry["configs"][name] = config
                    registry["functions"][name] = function
            except Exception as e:
                logger.error(f"Failed to create function from config {config_data}: {e}")
        return registry

    def _infer_function_type(self, function_name: str) -> str:
        """根据函数名称推断函数类型"""
        name_mapping = {
            "sharpe_ratio": "SHARPE_RATIO",
            "max_drawdown_penalty": "MAX_DRAWDOWN",
            "risk_adjusted_return": "RISK_ADJUSTED_RETURN",
            "profit_factor": "PROFIT_FACTOR",
            "win_rate": "WIN_RATE",
            "volatility_penalty": "VOLATILITY_PENALTY",
            "total_return": "TOTAL_RETURN",
            "sortino_ratio": "SORTINO_RATIO",
        }
        if function_name in name_mapping:
            return name_mapping[function_name]
        raise ValueError(f"无法推断函数类型: {function_name}")

    def _get_trader_type_adjustments(self, trader_type: str) -> dict[str, float]:
        """获取交易者类型的权重调整"""
        # 安全访问TraderType属性
        trader_type_value = getattr(trader_type, "value", trader_type)

        adjustments = {
            "CONSERVATIVE": {
                "sharpe_ratio": 0.4,
                "max_drawdown_penalty": 0.4,
                "volatility_penalty": 0.2,
            },
            "BALANCED": {
                "sharpe_ratio": 0.3,
                "max_drawdown_penalty": 0.3,
                "risk_adjusted_return": 0.2,
                "profit_factor": 0.2,
            },
            "AGGRESSIVE": {
                "risk_adjusted_return": 0.4,
                "profit_factor": 0.3,
                "win_rate": 0.3,
            },
        }
        return adjustments.get(trader_type_value, {})

    def get_available_presets(self) -> list[str]:
        """获取可用的预设配置列表"""
        return list(self._DEFAULT_CONFIGS.keys())

    def get_preset_config(self, preset_name: str) -> dict[str, Any]:
        """获取预设配置"""
        if preset_name not in self._DEFAULT_CONFIGS:
            raise ValueError(f"Unknown preset: {preset_name}")
        return self._DEFAULT_CONFIGS[preset_name].copy()

    def validate_config(self, config: dict) -> bool:
        """验证配置有效性"""
        try:
            # 检查函数类型是否支持
            function_type = config.get("function_type", "")
            if hasattr(self, "_FUNCTION_CLASSES") and function_type not in self._FUNCTION_CLASSES:
                return False
            # 检查权重是否有效
            weight = config.get("weight", 1.0)
            if weight < 0 or weight > 1:
                return False
            # 检查参数是否有效
            # 这里可以添加更详细的参数验证逻辑
            return True
        except Exception:
            return False

    def create(self, function_type: str, parameters: dict[str, Any] | None = None) -> Any:
        """创建实例的通用方法"""
        return self._create_instance(function_type=function_type, parameters=parameters)

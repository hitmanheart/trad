"""奖励函数工厂模块

提供奖励函数的创建和管理功能
"""

import logging
from typing import Any

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    RewardFunctionConfig,
    RewardFunctionType,
)
from share.types.business_types import TraderType
from zcore.evaluation.reward_functions import (
    MaxDrawdownPenalty,
    ProfitFactorReward,
    RiskAdjustedReturnReward,
    SharpeRatioReward,
    SortinoRatioReward,
    TotalReturnReward,
    TraderTypeSpecificReward,
    VolatilityPenaltyReward,
    WinRateReward,
)
from zcore.evaluation.reward_registry import RewardFunctionRegistry

logger = logging.getLogger(__name__)


class RewardFunctionFactory:
    """奖励函数工厂"""

    # 预定义的奖励函数类映射
    _FUNCTION_CLASSES = {
        RewardFunctionType.SHARPE_RATIO: SharpeRatioReward,
        RewardFunctionType.MAX_DRAWDOWN: MaxDrawdownPenalty,
        RewardFunctionType.RISK_ADJUSTED_RETURN: RiskAdjustedReturnReward,
        RewardFunctionType.PROFIT_FACTOR: ProfitFactorReward,
        RewardFunctionType.WIN_RATE: WinRateReward,
        RewardFunctionType.VOLATILITY_PENALTY: VolatilityPenaltyReward,
        RewardFunctionType.TOTAL_RETURN: TotalReturnReward,
        RewardFunctionType.SORTINO_RATIO: SortinoRatioReward,
    }

    @classmethod
    def get_supported_function_types(cls) -> list[RewardFunctionType]:
        """获取支持的函数类型"""
        return list(cls._FUNCTION_CLASSES.keys())

    @classmethod
    def validate_config(cls, config: RewardFunctionConfig) -> bool:
        """验证奖励函数配置"""
        if not config:
            raise ValueError("Config cannot be None")

        if not config.name or not config.name.strip():
            raise ValueError("Name cannot be empty")

        if config.weight < 0:
            raise ValueError("Weight must be non-negative")

        if config.function_type not in cls._FUNCTION_CLASSES:
            raise ValueError(f"Unsupported reward function type: {config.function_type}")

        return True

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

    @classmethod
    def create_trader_type_rewards(cls, trader_type: TraderType) -> list[IRewardFunction]:
        """为特定交易者类型创建奖励函数列表"""
        # 验证trader_type参数
        if not isinstance(trader_type, TraderType):
            raise ValueError("Unsupported trader type")

        # 根据交易者类型定义不同的权重配置
        weight_configs = {
            TraderType.STABLE: {
                RewardFunctionType.SHARPE_RATIO: 0.8,
                RewardFunctionType.MAX_DRAWDOWN: 1.2,
                RewardFunctionType.VOLATILITY_PENALTY: 1.0,
            },
            TraderType.TREND: {
                RewardFunctionType.SHARPE_RATIO: 1.0,
                RewardFunctionType.MAX_DRAWDOWN: 0.8,
                RewardFunctionType.VOLATILITY_PENALTY: 0.6,
            },
            TraderType.OPPORTUNISTIC: {
                RewardFunctionType.SHARPE_RATIO: 1.2,
                RewardFunctionType.MAX_DRAWDOWN: 0.6,
                RewardFunctionType.VOLATILITY_PENALTY: 0.4,
            },
        }

        weights = weight_configs.get(
            trader_type,
            {
                RewardFunctionType.SHARPE_RATIO: 1.0,
                RewardFunctionType.MAX_DRAWDOWN: 1.0,
                RewardFunctionType.VOLATILITY_PENALTY: 1.0,
            },
        )

        # 创建基础奖励函数
        base_functions = [
            cls.create_function(RewardFunctionType.SHARPE_RATIO),
            cls.create_function(RewardFunctionType.MAX_DRAWDOWN, {"max_acceptable_drawdown": 0.2}),
            cls.create_function(RewardFunctionType.VOLATILITY_PENALTY, {"target_volatility": 0.15}),
        ]

        # 添加交易者类型特定的奖励函数
        specific_function = cls.create_trader_specific_function(trader_type)

        rewards = []
        rewards.extend(base_functions)
        rewards.append(specific_function)

        # 为所有奖励函数添加config属性
        factory_instance = cls()  # 创建工厂实例
        for i, reward in enumerate(rewards):
            if not hasattr(reward, "config") or reward.config is None:
                # 创建默认配置
                if i < len(base_functions):
                    # 基础函数
                    function_types = [
                        RewardFunctionType.SHARPE_RATIO,
                        RewardFunctionType.MAX_DRAWDOWN,
                        RewardFunctionType.VOLATILITY_PENALTY,
                    ]
                    weight = weights.get(function_types[i], 1.0)
                    config = factory_instance.create_config(
                        name=f"{function_types[i].value}_for_{trader_type.value}",
                        function_type=function_types[i],
                        weight=weight,
                        trader_types=[trader_type],
                    )
                else:
                    # 特定函数
                    config = factory_instance.create_config(
                        name=f"trader_specific_{trader_type.value}",
                        function_type=RewardFunctionType.CUSTOM,
                        weight=1.0,
                        trader_types=[trader_type],
                    )
                reward.config = config

        return rewards

    @classmethod
    def create_preset_registry(
        cls,
        trader_types: list[TraderType] | None = None,
    ) -> RewardFunctionRegistry:
        """创建预设注册表"""
        registry = cls.create_registry_with_preset("balanced")

        if trader_types:
            # 为指定的交易者类型添加特定函数
            factory_instance = cls()  # 创建工厂实例
            for trader_type in trader_types:
                specific_function = cls.create_trader_specific_function(trader_type)
                specific_config = factory_instance.create_config(
                    name=specific_function.get_name(),  # 使用函数的实际名称
                    function_type=RewardFunctionType.CUSTOM,
                    weight=0.2,
                    trader_types=[trader_type],
                )
                registry.register(specific_config, specific_function)

        return registry

    @classmethod
    def create_function(
        cls,
        function_type: RewardFunctionType,
        parameters: dict[str, Any] | None = None,
    ) -> IRewardFunction:
        """创建奖励函数实例"""
        if function_type not in cls._FUNCTION_CLASSES:
            raise ValueError(f"Unsupported reward function type: {function_type}")

        function_class = cls._FUNCTION_CLASSES[function_type]

        if parameters:
            try:
                reward_func = function_class(**parameters)
            except TypeError as e:
                logger.warning(f"Invalid parameters for {function_type}: {e}, using defaults")
                reward_func = function_class()
        else:
            reward_func = function_class()

        # 确保返回的对象不为None
        if reward_func is None:
            raise ValueError(f"Failed to create reward function for type: {function_type}")

        return reward_func

    @classmethod
    def create_trader_specific_function(cls, trader_type: TraderType) -> IRewardFunction:
        """创建交易者类型特定的奖励函数"""
        return TraderTypeSpecificReward(trader_type)

    @classmethod
    def get_default_parameters(cls, function_type: RewardFunctionType) -> dict[str, Any]:
        """获取奖励函数类型的默认参数"""
        # 验证function_type参数
        if not isinstance(function_type, RewardFunctionType):
            raise ValueError("Unsupported function type")

        default_params = {
            RewardFunctionType.SHARPE_RATIO: {"risk_free_rate": 0.02},
            RewardFunctionType.MAX_DRAWDOWN: {"max_acceptable_drawdown": 0.2},
            RewardFunctionType.VOLATILITY_PENALTY: {"target_volatility": 0.15},
            RewardFunctionType.RISK_ADJUSTED_RETURN: {"risk_penalty_factor": 0.5},
            RewardFunctionType.PROFIT_FACTOR: {},
            RewardFunctionType.WIN_RATE: {},
            RewardFunctionType.TOTAL_RETURN: {},
            RewardFunctionType.SORTINO_RATIO: {"risk_free_rate": 0.02},
        }

        return default_params.get(function_type, {})

    def create_config(
        self,
        name: str,
        function_type: RewardFunctionType,
        weight: float = 1.0,
        parameters: dict[str, Any] | None = None,
        trader_types: list[TraderType] | None = None,
        enabled: bool = True,
        description: str | None = None,
    ) -> RewardFunctionConfig:
        """创建奖励函数配置"""
        # 验证参数
        if weight is None:
            raise ValueError("Weight cannot be None")
        if weight < 0:
            raise ValueError("Weight must be non-negative")
        if not name or not name.strip():
            raise ValueError("Name cannot be empty")

        return RewardFunctionConfig(
            name=name,
            function_type=function_type,
            weight=weight,
            parameters=parameters or {},
            trader_types=trader_types or [],
            enabled=enabled,
            description=description,
        )

    def create_reward_function(self, config: RewardFunctionConfig) -> IRewardFunction:
        """根据配置创建奖励函数实例"""
        # 验证配置
        self.validate_config(config)

        # 创建函数实例
        reward_func = self.create_function(config.function_type, config.parameters)

        # 设置配置
        reward_func.config = config

        return reward_func

    @classmethod
    def create_registry_with_preset(cls, preset_name: str) -> RewardFunctionRegistry:
        """从预设配置创建注册表"""
        registry = RewardFunctionRegistry()
        preset_config = cls._DEFAULT_CONFIGS.get(preset_name)

        if not preset_config:
            raise ValueError(f"Unknown preset: {preset_name}")

        factory_instance = cls()  # 创建工厂实例
        for func_name, config_data in preset_config.items():
            try:
                # 根据函数名推断类型
                function_type = cls._infer_function_type(func_name)

                # 创建配置
                config = factory_instance.create_config(
                    name=func_name,
                    function_type=function_type,
                    weight=config_data.get("weight", 1.0),
                    parameters=config_data.get("parameters", {}),
                    trader_types=config_data.get("trader_types"),
                    enabled=config_data.get("enabled", True),
                )

                # 创建函数实例
                function = cls.create_function(function_type, config.parameters)

                # 注册到注册表
                registry.register(config, function)

            except Exception as e:
                logger.error(f"Failed to create function {func_name}: {e}")

        return registry

    @classmethod
    def create_trader_type_registry(
        cls,
        trader_type: TraderType,
        base_preset: str = "balanced",
    ) -> RewardFunctionRegistry:
        """为特定交易者类型创建优化的注册表"""
        registry = cls.create_registry_with_preset(base_preset)

        # 添加交易者类型特定的奖励函数
        factory_instance = cls()  # 创建工厂实例
        specific_function = cls.create_trader_specific_function(trader_type)
        specific_config = factory_instance.create_config(
            name=specific_function.get_name(),
            function_type=RewardFunctionType.CUSTOM,
            weight=0.3,  # 给特定函数较高权重
            trader_types=[trader_type],
        )

        registry.register(specific_config, specific_function)

        return registry

    @classmethod
    def create_registry_from_configs(cls, configs: list[dict[str, Any]]) -> RewardFunctionRegistry:
        """从配置字典创建注册表"""
        registry = RewardFunctionRegistry()
        factory_instance = cls()  # 创建工厂实例

        for config_data in configs:
            try:
                name = config_data["name"]
                function_type_str = config_data["function_type"]
                function_type = RewardFunctionType(function_type_str)

                # 创建配置
                config = factory_instance.create_config(
                    name=name,
                    function_type=function_type,
                    weight=config_data.get("weight", 1.0),
                    parameters=config_data.get("parameters", {}),
                    trader_types=config_data.get("trader_types"),
                    enabled=config_data.get("enabled", True),
                )

                # 创建函数实例
                if function_type == RewardFunctionType.CUSTOM:
                    # 自定义函数需要特殊处理
                    trader_type_str = config_data.get("trader_type")
                    if trader_type_str:
                        trader_type = TraderType(trader_type_str)
                        function = cls.create_trader_specific_function(trader_type)
                    else:
                        raise ValueError("Custom function requires trader_type")
                else:
                    function = cls.create_function(function_type, config.parameters)

                # 注册到注册表
                registry.register(config, function)

            except Exception as e:
                logger.error(f"Failed to create custom function {config_data}: {e}")

        return registry

    @classmethod
    def _infer_function_type(cls, func_name: str) -> RewardFunctionType:
        """根据函数名推断奖励函数类型"""
        name_mapping = {
            "sharpe_ratio": RewardFunctionType.SHARPE_RATIO,
            "max_drawdown_penalty": RewardFunctionType.MAX_DRAWDOWN,
            "risk_adjusted_return": RewardFunctionType.RISK_ADJUSTED_RETURN,
            "profit_factor": RewardFunctionType.PROFIT_FACTOR,
            "win_rate": RewardFunctionType.WIN_RATE,
            "volatility_penalty": RewardFunctionType.VOLATILITY_PENALTY,
            "total_return": RewardFunctionType.TOTAL_RETURN,
            "sortino_ratio": RewardFunctionType.SORTINO_RATIO,
        }

        return name_mapping.get(func_name, RewardFunctionType.CUSTOM)

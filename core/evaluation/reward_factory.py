"""
奖励函数工厂

提供便捷的奖励函数创建、配置和注册方法。
支持预定义配置和自定义奖励函数。
"""

import logging
from typing import Any

from contracts.reward_function_contracts import (
    IRewardFunction,
    RewardFunctionConfig,
    RewardFunctionType,
)
from core.enums import TraderType

from .reward_functions import (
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
from .reward_registry import RewardFunctionRegistry

logger = logging.getLogger(__name__)


class RewardFunctionFactory:
    """奖励函数工厂"""

    # 预定义的奖励函数类映射
    _FUNCTION_CLASSES: dict[RewardFunctionType, type[IRewardFunction]] = {
        RewardFunctionType.SHARPE_RATIO: SharpeRatioReward,
        RewardFunctionType.MAX_DRAWDOWN: MaxDrawdownPenalty,
        RewardFunctionType.RISK_ADJUSTED_RETURN: RiskAdjustedReturnReward,
        RewardFunctionType.PROFIT_FACTOR: ProfitFactorReward,
        RewardFunctionType.WIN_RATE: WinRateReward,
        RewardFunctionType.VOLATILITY_PENALTY: VolatilityPenaltyReward,
        RewardFunctionType.TOTAL_RETURN: TotalReturnReward,
        RewardFunctionType.SORTINO_RATIO: SortinoRatioReward,
    }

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
    def create_reward_function(cls, config: RewardFunctionConfig) -> IRewardFunction:
        """根据配置创建奖励函数实例"""
        return cls.create_function(config.function_type, config.parameters)

    @classmethod
    def create_trader_type_rewards(cls, trader_type: TraderType) -> list[IRewardFunction]:
        """为特定交易者类型创建奖励函数列表"""
        rewards = []

        # 创建基础奖励函数
        base_functions = [
            cls.create_function(RewardFunctionType.SHARPE_RATIO, {"risk_free_rate": 0.02}),
            cls.create_function(RewardFunctionType.MAX_DRAWDOWN, {"max_acceptable_drawdown": 0.2}),
            cls.create_function(RewardFunctionType.VOLATILITY_PENALTY, {"penalty_factor": 0.5}),
        ]

        # 添加交易者类型特定的奖励函数
        specific_function = cls.create_trader_specific_function(trader_type)

        rewards.extend(base_functions)
        rewards.append(specific_function)

        return rewards

    @classmethod
    def create_preset_registry(
        cls, trader_types: list[TraderType] | None = None
    ) -> RewardFunctionRegistry:
        """创建预设注册表"""
        registry = cls.create_registry_with_preset("balanced")

        if trader_types:
            # 为指定的交易者类型添加特定函数
            for trader_type in trader_types:
                specific_function = cls.create_trader_specific_function(trader_type)
                specific_config = cls.create_config(
                    name=f"{trader_type.value}_specific",
                    function_type=RewardFunctionType.CUSTOM,
                    weight=0.2,
                    trader_types=[trader_type],
                )
                registry.register(specific_config, specific_function)

        return registry

    @classmethod
    def create_function(
        cls, function_type: RewardFunctionType, parameters: dict[str, Any] | None = None
    ) -> IRewardFunction:
        """创建奖励函数实例"""
        if function_type not in cls._FUNCTION_CLASSES:
            raise ValueError(f"Unsupported function type: {function_type}")

        function_class = cls._FUNCTION_CLASSES[function_type]

        if parameters:
            try:
                return function_class(**parameters)
            except TypeError as e:
                logger.warning(f"Invalid parameters for {function_type}: {e}, using defaults")
                return function_class()
        else:
            return function_class()

    @classmethod
    def create_trader_specific_function(cls, trader_type: TraderType) -> IRewardFunction:
        """创建交易者类型特定的奖励函数"""
        return TraderTypeSpecificReward(trader_type)

    @classmethod
    def create_config(
        cls,
        name: str,
        function_type: RewardFunctionType,
        weight: float = 1.0,
        parameters: dict[str, Any] | None = None,
        trader_types: list[TraderType] | None = None,
        enabled: bool = True,
    ) -> RewardFunctionConfig:
        """创建奖励函数配置"""
        return RewardFunctionConfig(
            name=name,
            function_type=function_type,
            weight=weight,
            parameters=parameters or {},
            enabled=enabled,
            trader_types=trader_types,
        )

    @classmethod
    def create_registry_with_preset(cls, preset_name: str) -> RewardFunctionRegistry:
        """使用预设配置创建注册表"""
        if preset_name not in cls._DEFAULT_CONFIGS:
            raise ValueError(f"Unknown preset: {preset_name}")

        registry = RewardFunctionRegistry()
        preset_config = cls._DEFAULT_CONFIGS[preset_name]

        for func_name, config_data in preset_config.items():
            try:
                # 根据函数名推断类型
                function_type = cls._infer_function_type(func_name)

                # 创建配置
                config = cls.create_config(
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
        cls, trader_type: TraderType, base_preset: str = "balanced"
    ) -> RewardFunctionRegistry:
        """为特定交易者类型创建优化的注册表"""
        registry = cls.create_registry_with_preset(base_preset)

        # 添加交易者类型特定的奖励函数
        specific_function = cls.create_trader_specific_function(trader_type)
        specific_config = cls.create_config(
            name=specific_function.get_name(),
            function_type=RewardFunctionType.CUSTOM,
            weight=0.3,  # 给特定函数较高权重
            trader_types=[trader_type],
        )

        registry.register(specific_config, specific_function)

        # 根据交易者类型调整权重
        weight_adjustments = cls._get_trader_type_adjustments(trader_type)
        if weight_adjustments:
            registry.update_weights(weight_adjustments)

        return registry

    @classmethod
    def create_custom_registry(
        cls, function_configs: list[dict[str, Any]]
    ) -> RewardFunctionRegistry:
        """使用自定义配置创建注册表"""
        registry = RewardFunctionRegistry()

        for config_data in function_configs:
            try:
                # 解析配置
                name = config_data["name"]
                function_type_str = config_data["function_type"]
                function_type = RewardFunctionType(function_type_str)

                # 创建配置
                config = cls.create_config(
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
        """根据函数名推断函数类型"""
        type_mapping = {
            "sharpe_ratio": RewardFunctionType.SHARPE_RATIO,
            "max_drawdown_penalty": RewardFunctionType.MAX_DRAWDOWN,
            "risk_adjusted_return": RewardFunctionType.RISK_ADJUSTED_RETURN,
            "profit_factor": RewardFunctionType.PROFIT_FACTOR,
            "win_rate": RewardFunctionType.WIN_RATE,
            "volatility_penalty": RewardFunctionType.VOLATILITY_PENALTY,
        }

        return type_mapping.get(func_name, RewardFunctionType.CUSTOM)

    @classmethod
    def _get_trader_type_adjustments(cls, trader_type: TraderType) -> dict[str, float] | None:
        """获取交易者类型的权重调整"""
        adjustments = {
            TraderType.STABLE: {
                "max_drawdown_penalty": 1.5,  # 稳定型更重视风险控制
                "volatility_penalty": 1.3,
                "sharpe_ratio": 0.8,
            },
            TraderType.TREND: {
                "risk_adjusted_return": 1.3,  # 趋势型重视风险调整收益
                "profit_factor": 1.2,
                "max_drawdown_penalty": 0.8,
            },
            TraderType.OPPORTUNISTIC: {
                "profit_factor": 1.5,  # 机会型重视盈利能力
                "win_rate": 1.2,
                "volatility_penalty": 0.7,
            },
            TraderType.EXPLORER: {
                "sharpe_ratio": 0.9,  # 探索型对传统指标权重较低
                "max_drawdown_penalty": 0.9,
                # 主要依赖特定函数
            },
        }

        return adjustments.get(trader_type)

    @classmethod
    def get_available_presets(cls) -> list[str]:
        """获取可用的预设配置名称"""
        return list(cls._DEFAULT_CONFIGS.keys())

    @classmethod
    def get_supported_function_types(cls) -> list[RewardFunctionType]:
        """获取支持的奖励函数类型"""
        return list(cls._FUNCTION_CLASSES.keys()) + [RewardFunctionType.CUSTOM]

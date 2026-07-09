"""奖励函数工厂模块

提供奖励函数的创建和管理功能
"""

import logging
from collections.abc import Mapping
from typing import cast

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    JsonDict,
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


def _as_float(value: object, default: float) -> float:
    try:
        if isinstance(value, (str, bytes, int, float)):
            return float(value)
        float_method = getattr(value, "__float__", None)
        if callable(float_method):
            float_value = float_method()
            if isinstance(float_value, float):
                return float_value
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            index_value = index_method()
            if isinstance(index_value, int):
                return float(index_value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _as_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    return default


def _as_parameters(value: object) -> JsonDict:
    if isinstance(value, dict):
        return cast(JsonDict, value)
    return {}


def _as_trader_types(value: object) -> list[TraderType] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        return None
    parsed: list[TraderType] = []
    for item in value:
        if isinstance(item, TraderType):
            parsed.append(item)
        elif isinstance(item, str):
            try:
                parsed.append(TraderType(item))
            except (TypeError, ValueError):
                continue
    return parsed or None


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
    _DEFAULT_CONFIGS: dict[str, dict[str, JsonDict]] = {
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

        factory_instance = cls()

        base_function_types = [
            RewardFunctionType.SHARPE_RATIO,
            RewardFunctionType.MAX_DRAWDOWN,
            RewardFunctionType.VOLATILITY_PENALTY,
        ]
        base_parameters = {
            RewardFunctionType.SHARPE_RATIO: {},
            RewardFunctionType.MAX_DRAWDOWN: {"max_acceptable_drawdown": 0.2},
            RewardFunctionType.VOLATILITY_PENALTY: {"target_volatility": 0.15},
        }

        rewards: list[IRewardFunction] = []
        for function_type in base_function_types:
            config = factory_instance.create_config(
                name=f"{function_type.value}_for_{trader_type.value}",
                function_type=function_type,
                weight=weights.get(function_type, 1.0),
                parameters=base_parameters.get(function_type, {}),
                trader_types=[trader_type],
            )
            rewards.append(factory_instance.create_reward_function(config))

        # 交易者类型特定奖励函数（通过构造参数锁定 trader_type）
        specific_config = factory_instance.create_config(
            name=f"trader_specific_{trader_type.value}",
            function_type=RewardFunctionType.CUSTOM,
            weight=1.0,
            trader_types=[trader_type],
        )
        rewards.append(TraderTypeSpecificReward(trader_type=trader_type, config=specific_config))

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
        parameters: Mapping[str, object] | None = None,
        *,
        config: RewardFunctionConfig | None = None,
    ) -> IRewardFunction:
        """创建奖励函数实例"""
        if function_type not in cls._FUNCTION_CLASSES:
            raise ValueError(f"Unsupported reward function type: {function_type}")
        if function_type == RewardFunctionType.CUSTOM:
            raise ValueError("CUSTOM reward function must be created via create_trader_specific_function()")

        function_class = cls._FUNCTION_CLASSES[function_type]

        kwargs = dict(parameters or {})
        if config is not None:
            try:
                reward_func = function_class(config=config, **kwargs)
            except TypeError:
                try:
                    reward_func = function_class(config=config)
                except TypeError as e:
                    logger.warning("Invalid parameters for %s: %s, using defaults", function_type, e)
                    reward_func = function_class()
        else:
            if kwargs:
                try:
                    reward_func = function_class(**kwargs)
                except TypeError as e:
                    logger.warning("Invalid parameters for %s: %s, using defaults", function_type, e)
                    reward_func = function_class()
            else:
                reward_func = function_class()

        # 确保返回对象满足奖励函数接口
        if not isinstance(reward_func, IRewardFunction):
            raise ValueError(f"Failed to create reward function for type: {function_type}")

        return reward_func

    @classmethod
    def create_trader_specific_function(cls, trader_type: TraderType) -> IRewardFunction:
        """创建交易者类型特定的奖励函数"""
        return TraderTypeSpecificReward(trader_type)

    @classmethod
    def get_default_parameters(cls, function_type: RewardFunctionType) -> JsonDict:
        """获取奖励函数类型的默认参数"""
        # 验证function_type参数
        if not isinstance(function_type, RewardFunctionType):
            raise ValueError("Unsupported function type")

        default_params: dict[RewardFunctionType, JsonDict] = {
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
        parameters: Mapping[str, object] | None = None,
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
            parameters=dict(parameters or {}),
            trader_types=trader_types or [],
            enabled=enabled,
            description=description,
        )

    def create_reward_function(self, config: RewardFunctionConfig) -> IRewardFunction:
        """根据配置创建奖励函数实例"""
        # 验证配置
        self.validate_config(config)

        if config.function_type == RewardFunctionType.CUSTOM:
            if not config.trader_types:
                raise ValueError(
                    "CUSTOM reward function requires a single TraderType in config.trader_types"
                )
            trader_type = config.trader_types[0]
            if not isinstance(trader_type, TraderType):
                raise ValueError(
                    "CUSTOM reward function requires a single TraderType in config.trader_types"
                )
            return TraderTypeSpecificReward(trader_type=trader_type, config=config)

        reward_func = self.create_function(
            config.function_type,
            _as_parameters(config.parameters),
            config=config,
        )
        config.name = reward_func.get_name()
        config.function_type = reward_func.get_type()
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
                    weight=_as_float(config_data.get("weight"), 1.0),
                    parameters=_as_parameters(config_data.get("parameters")),
                    trader_types=_as_trader_types(config_data.get("trader_types")),
                    enabled=_as_bool(config_data.get("enabled"), True),
                )

                # 创建函数实例
                function = cls.create_function(function_type, config.parameters)

                # 注册到注册表
                registry.register(config, function)

            except (TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("Failed to create function %s: %s", func_name, e)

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
    def create_registry_from_configs(
        cls,
        configs: list[Mapping[str, object]],
    ) -> RewardFunctionRegistry:
        """从配置字典创建注册表"""
        registry = RewardFunctionRegistry()
        factory_instance = cls()  # 创建工厂实例

        for config_data in configs:
            try:
                name = config_data["name"]
                function_type_str = config_data["function_type"]
                if not isinstance(name, str):
                    raise TypeError("name must be a string")
                if not isinstance(function_type_str, str):
                    raise TypeError("function_type must be a string")
                function_type = RewardFunctionType(function_type_str)

                # 创建配置
                config = factory_instance.create_config(
                    name=name,
                    function_type=function_type,
                    weight=_as_float(config_data.get("weight", 1.0), 1.0),
                    parameters=_as_parameters(config_data.get("parameters", {})),
                    trader_types=_as_trader_types(config_data.get("trader_types")),
                    enabled=_as_bool(config_data.get("enabled", True), True),
                )

                # 创建函数实例
                if function_type == RewardFunctionType.CUSTOM:
                    # 自定义函数需要特殊处理
                    trader_type_str = config_data.get("trader_type")
                    if isinstance(trader_type_str, str) and trader_type_str:
                        trader_type = TraderType(trader_type_str)
                        function = cls.create_trader_specific_function(trader_type)
                    else:
                        raise ValueError("Custom function requires trader_type")
                else:
                    function = cls.create_function(function_type, config.parameters)

                # 注册到注册表
                registry.register(config, function)

            except (TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("Failed to create custom function %s: %s", config_data, e)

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

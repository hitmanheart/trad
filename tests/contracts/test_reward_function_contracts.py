"""
奖励函数契约测试

验证奖励函数抽象层的接口签名、字段完整性和错误码约定。确保所有实现类都符合契约规范。
"""

from typing import cast

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)
from share.types.business_types import TraderType
from zcore.evaluation import (
    BaseRewardFunction,
    MaxDrawdownPenalty,
    ProfitFactorReward,
    RewardFunctionFactory,
    RewardFunctionRegistry,
    RiskAdjustedReturnReward,
    SharpeRatioReward,
    TraderTypeSpecificReward,
    VolatilityPenaltyReward,
    WinRateReward,
)


class TestRewardFunctionContracts:
    """奖励函数契约测试"""

    def test_ireward_function_interface_exists(self) -> None:
        """测试IRewardFunction接口存在"""
        # 验证接口方法存在
        assert hasattr(IRewardFunction, "calculate")
        assert hasattr(IRewardFunction, "get_name")
        assert hasattr(IRewardFunction, "get_type")
        assert hasattr(IRewardFunction, "is_applicable")
        assert hasattr(IRewardFunction, "validate_context")

    def test_base_reward_function_implements_interface(self) -> None:
        """测试BaseRewardFunction实现了IRewardFunction接口"""
        # BaseRewardFunction是抽象类，不能直接实例化
        # 我们测试具体实现类是否实现了接口
        config = RewardFunctionConfig(
            name="test_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={"risk_free_rate": 0.02},
        )

        # 使用具体实现类进行测试
        sharpe_reward = SharpeRatioReward(config)

        # 验证实现了接口方法
        assert hasattr(sharpe_reward, "calculate")
        assert hasattr(sharpe_reward, "get_name")
        assert hasattr(sharpe_reward, "get_type")
        assert hasattr(sharpe_reward, "is_applicable")
        assert hasattr(sharpe_reward, "validate_context")

        # 验证方法可调用
        assert callable(sharpe_reward.calculate)
        assert callable(sharpe_reward.get_name)
        assert callable(sharpe_reward.get_type)
        assert callable(sharpe_reward.is_applicable)
        assert callable(sharpe_reward.validate_context)

    def test_reward_calculation_context_fields(self) -> None:
        """测试RewardCalculationContext字段完整性"""
        context = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={
                "returns": 0.05,
                "sharpe_ratio": 1.2,
                "max_drawdown": -0.1,
                "volatility": 0.15,
                "win_rate": 0.65,
            },
            historical_data={"prices": [100, 101, 102], "volumes": [1000, 1100, 900]},
            metadata={"test": "value"},
        )

        # 验证必需字段存在
        assert hasattr(context, "trader_type")
        assert hasattr(context, "performance_metrics")
        assert hasattr(context, "historical_data")
        assert hasattr(context, "metadata")

        # 验证字段类型
        assert isinstance(context.trader_type, TraderType)
        assert isinstance(context.performance_metrics, dict)
        assert isinstance(context.historical_data, dict)
        assert isinstance(context.metadata, dict)

    def test_reward_result_fields(self) -> None:
        """测试RewardResult字段完整性"""
        result = RewardResult(
            value=0.85,
            function_name="sharpe_ratio",
            weight=0.5,
            weighted_value=0.425,
            metadata={"calculation_time": "2024-01-01"},
        )

        # 验证必需字段存在
        assert hasattr(result, "value")
        assert hasattr(result, "function_name")
        assert hasattr(result, "weight")
        assert hasattr(result, "weighted_value")
        assert hasattr(result, "metadata")

        # 验证字段类型和值
        assert isinstance(result.value, float)
        assert isinstance(result.function_name, str)
        assert isinstance(result.weight, float)
        assert isinstance(result.weighted_value, float)
        assert isinstance(result.metadata, dict)
        assert result.value == 0.85
        assert result.function_name == "sharpe_ratio"

    def test_reward_function_config_validation(self) -> None:
        """测试RewardFunctionConfig配置验证"""
        # 测试有效配置
        valid_config = RewardFunctionConfig(
            name="sharpe_ratio",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )

        assert valid_config.name == "sharpe_ratio"
        assert valid_config.function_type == RewardFunctionType.SHARPE_RATIO
        assert valid_config.weight == 0.5
        assert valid_config.parameters is not None
        assert valid_config.parameters["risk_free_rate"] == 0.02

        # 测试权重边界
        config_zero_weight = RewardFunctionConfig(
            name="test", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.0, parameters={}
        )
        assert config_zero_weight.weight == 0.0

    def test_concrete_reward_functions_implement_interface(self) -> None:
        """测试具体奖励函数实现接口"""
        # 创建测试上下文
        context = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={
                "returns": 0.05,
                "volatility": 0.15,
                "max_drawdown": -0.1,
                "sharpe_ratio": 1.2,
                "win_rate": 0.65,
                "gross_profit": 1000.0,
                "gross_loss": 500.0,
            },
            historical_data={"prices": [100, 105, 110]},
            metadata={},
        )

        # 测试具体实现类
        concrete_functions = [
            SharpeRatioReward(risk_free_rate=0.02),
            MaxDrawdownPenalty(max_acceptable_drawdown=0.2),
            RiskAdjustedReturnReward(risk_penalty_factor=0.5),
            ProfitFactorReward(),
            WinRateReward(),
            VolatilityPenaltyReward(target_volatility=0.15),
        ]

        for func in concrete_functions:
            # 验证接口方法存在
            assert hasattr(func, "calculate")
            assert hasattr(func, "get_name")
            assert hasattr(func, "get_type")
            assert hasattr(func, "is_applicable")

            # 验证validate_context返回布尔值
            assert isinstance(func.validate_context(context), bool)

            # 验证calculate返回float值（不是RewardResult）
            result = func.calculate(context)
            assert isinstance(result, float)

    def test_registry_interface_compliance(self) -> None:
        """测试注册表接口合规性"""
        registry = RewardFunctionRegistry()

        # 验证IRewardFunctionRegistry接口方法存在
        assert hasattr(registry, "register")
        assert hasattr(registry, "unregister")
        assert hasattr(registry, "get_function")
        assert hasattr(registry, "list_functions")
        assert hasattr(registry, "calculate_rewards")

        # 测试注册功能 - 使用与函数实际名称匹配的配置
        reward_func = SharpeRatioReward()
        config = RewardFunctionConfig(
            name="sharpe_ratio",  # 使用函数实际名称
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )
        registry.register(config, reward_func)

        # 验证注册成功
        retrieved_func = registry.get_function("sharpe_ratio")
        assert retrieved_func is not None
        assert retrieved_func == reward_func

        # 验证列表功能
        functions = registry.list_functions()
        assert "sharpe_ratio" in functions

    def test_trader_type_specific_reward_contract(self) -> None:
        """测试交易者类型特定奖励函数契约"""
        # 创建交易者类型特定奖励函数
        trader_specific_reward = TraderTypeSpecificReward(TraderType.STABLE)

        # 验证接口实现
        assert hasattr(trader_specific_reward, "calculate")
        assert hasattr(trader_specific_reward, "get_name")
        assert hasattr(trader_specific_reward, "get_type")
        assert hasattr(trader_specific_reward, "is_applicable")
        assert hasattr(trader_specific_reward, "validate_context")

        # 测试不同交易者类型的计算
        for trader_type in TraderType:
            context = RewardCalculationContext(
                trader_type=trader_type,
                performance_metrics={
                    "returns": 0.05,
                    "volatility": 0.15,
                    "trend_capture_ratio": 0.8,
                    "reaction_speed": 0.7,
                },
                historical_data={},
                metadata={},
            )

            # 创建对应类型的奖励函数
            type_specific_reward = TraderTypeSpecificReward(trader_type)

            # 验证方法可调用
            assert callable(type_specific_reward.calculate)
            assert callable(type_specific_reward.get_name)
            assert callable(type_specific_reward.get_type)
            assert callable(type_specific_reward.is_applicable)
            assert callable(type_specific_reward.validate_context)

            # 验证计算结果
            result = type_specific_reward.calculate(context)
            assert isinstance(result, float)
            assert 0.0 <= result <= 1.0

    def test_error_handling_contracts(self) -> None:
        """测试错误处理契约"""
        # 测试无效上下文处理 - None trader_type
        invalid_context = RewardCalculationContext(
            trader_type=cast(TraderType, None),  # None类型会导致验证失败
            performance_metrics={},
            historical_data={},
            metadata={},
        )

        reward_func = SharpeRatioReward(risk_free_rate=0.02)

        # 验证上下文验证失败
        assert not reward_func.validate_context(invalid_context)

        # 测试有效上下文但缺少必要指标的情况
        valid_context_missing_metrics = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={},  # 空指标字典
            historical_data={},
            metadata={},
        )

        # 验证计算时的错误处理 - 应该抛出异常或返回默认值
        try:
            result = reward_func.calculate(valid_context_missing_metrics)
            # 如果没有抛出异常，验证返回值类型
            assert isinstance(result, float)
            assert result == 0.0  # 缺少指标时应返回0
        except ValueError:
            # 预期的异常，测试通过
            pass

    def test_factory_contract_compliance(self) -> None:
        """测试工厂类契约合规性"""
        factory = RewardFunctionFactory()

        # 验证工厂方法存在
        assert hasattr(factory, "create_reward_function")
        assert hasattr(factory, "create_trader_type_rewards")
        assert hasattr(factory, "create_config")
        assert hasattr(factory, "create_preset_registry")

        # 测试创建奖励函数
        config = factory.create_config(
            name="factory_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.8,
            parameters={"risk_free_rate": 0.025},
        )

        reward_func = factory.create_reward_function(config)
        assert isinstance(reward_func, BaseRewardFunction)
        # SharpeRatioReward硬编码名称为"sharpe_ratio"，不使用config.name
        assert reward_func.get_name() == "sharpe_ratio"

        # 测试交易者类型特定奖励函数创建
        trader_rewards = factory.create_trader_type_rewards(TraderType.STABLE)
        assert isinstance(trader_rewards, list)
        assert len(trader_rewards) > 0

        for reward in trader_rewards:
            assert isinstance(reward, BaseRewardFunction)

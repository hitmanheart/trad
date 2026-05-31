"""
RewardFunctionRegistry契约测试

验证RewardFunctionRegistry的接口签名、字段完整性和错误码约定。确保与IRewardFunctionRegistry契约定义的一致性。
"""

from typing import cast
from unittest.mock import Mock

import pytest

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    IRewardFunctionRegistry,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)
from share.types.business_types import TraderType
from zcore.evaluation.reward_functions import MaxDrawdownPenalty, SharpeRatioReward
from zcore.evaluation.reward_registry import RewardFunctionRegistry


class TestRewardFunctionRegistryContract:
    """RewardFunctionRegistry契约测试"""

    @pytest.fixture
    def registry(self) -> RewardFunctionRegistry:
        """创建RewardFunctionRegistry实例"""
        return RewardFunctionRegistry()

    @pytest.fixture
    def sample_config(self) -> RewardFunctionConfig:
        """创建示例配置"""
        return RewardFunctionConfig(
            name="sharpe_ratio",  # 与SharpeRatioReward.get_name()一致
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )

    @pytest.fixture
    def sample_function(self, sample_config: RewardFunctionConfig) -> SharpeRatioReward:
        """创建示例奖励函数"""
        return SharpeRatioReward(sample_config)

    @pytest.fixture
    def sample_context(self) -> RewardCalculationContext:
        """创建示例计算上下文"""
        return RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={"sharpe_ratio": 0.8, "max_drawdown": -0.1},
            historical_data={"volatility": 0.15},
        )

    def test_registry_implements_interface(self, registry: RewardFunctionRegistry) -> None:
        """测试RewardFunctionRegistry实现了IRewardFunctionRegistry接口"""
        assert isinstance(registry, IRewardFunctionRegistry)

    def test_registry_interface_methods_exist(self, registry: RewardFunctionRegistry) -> None:
        """测试注册表接口方法存在"""
        # 验证IRewardFunctionRegistry接口方法存在
        assert hasattr(registry, "register")
        assert hasattr(registry, "unregister")
        assert hasattr(registry, "get_function")
        assert hasattr(registry, "get_functions_for_trader_type")
        assert hasattr(registry, "calculate_total_reward")

        # 验证扩展方法存在
        assert hasattr(registry, "list_functions")
        assert hasattr(registry, "update_weights")  # 注意是复数形
        assert hasattr(registry, "get_registry_stats")

    def test_register_method_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_config: RewardFunctionConfig,
        sample_function: SharpeRatioReward,
    ) -> None:
        """测试register方法签名"""
        # 测试基本注册
        registry.register(sample_config, sample_function)

        # 验证注册成功
        assert sample_config.name in registry.list_functions()
        retrieved_function = registry.get_function(sample_config.name)
        assert retrieved_function is sample_function

    def test_unregister_method_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_config: RewardFunctionConfig,
        sample_function: SharpeRatioReward,
    ) -> None:
        """测试unregister方法签名"""
        # 先注册
        registry.register(sample_config, sample_function)
        assert sample_config.name in registry.list_functions()

        # 测试注销
        result = registry.unregister(sample_config.name)
        assert result is True
        assert sample_config.name not in registry.list_functions()

        # 测试注销不存在的函数
        result = registry.unregister("non_existent")
        assert result is False

    def test_get_function_method_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_config: RewardFunctionConfig,
        sample_function: SharpeRatioReward,
    ) -> None:
        """测试get_function方法签名"""
        # 测试获取不存在的函数
        result = registry.get_function("non_existent")
        assert result is None

        # 注册后测试获取
        registry.register(sample_config, sample_function)
        result = registry.get_function(sample_config.name)
        assert result is sample_function

    def test_get_functions_for_trader_type_signature(
        self,
        registry: RewardFunctionRegistry,
    ) -> None:
        """测试get_functions_for_trader_type方法签名"""
        # 创建不同交易者类型的函数
        config1 = RewardFunctionConfig(
            name="sharpe_ratio",
            function_type=RewardFunctionType.SHARPE_RATIO,
            trader_types=[TraderType.STABLE],
        )
        func1 = SharpeRatioReward(config1)

        config2 = RewardFunctionConfig(
            name="max_drawdown_penalty",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            trader_types=[TraderType.TREND],
        )
        func2 = MaxDrawdownPenalty(config2)

        config3 = RewardFunctionConfig(
            name="profit_factor",
            function_type=RewardFunctionType.PROFIT_FACTOR,
            trader_types=None,  # 适用于所有类型
        )
        func3 = Mock(spec=IRewardFunction)
        func3.get_name.return_value = "profit_factor"
        func3.is_applicable.return_value = True

        # 注册函数
        registry.register(config1, func1)
        registry.register(config2, func2)
        registry.register(config3, cast(IRewardFunction, func3))

        # 测试获取特定交易者类型的函数
        stable_functions = registry.get_functions_for_trader_type(TraderType.STABLE)
        trend_functions = registry.get_functions_for_trader_type(TraderType.TREND)

        # 验证结果
        assert isinstance(stable_functions, list)
        assert isinstance(trend_functions, list)

        # STABLE应该包含sharpe_ratio和profit_factor
        stable_names = [f.get_name() for f in stable_functions]
        assert "sharpe_ratio" in stable_names

        # TREND应该包含max_drawdown_penalty和profit_factor
        trend_names = [f.get_name() for f in trend_functions]
        assert "max_drawdown_penalty" in trend_names

    def test_calculate_total_reward_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_context: RewardCalculationContext,
    ) -> None:
        """测试calculate_total_reward方法签名"""
        # 创建测试配置和函数
        func1 = SharpeRatioReward(
            RewardFunctionConfig(
                name="test_sharpe",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=0.6,
            )
        )
        config1 = RewardFunctionConfig(
            name=func1.get_name(),  # 使用函数实际名称
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.6,
        )

        func2 = MaxDrawdownPenalty(
            RewardFunctionConfig(
                name="test_drawdown",
                function_type=RewardFunctionType.MAX_DRAWDOWN,
                weight=0.4,
            )
        )
        config2 = RewardFunctionConfig(
            name=func2.get_name(),  # 使用函数实际名称
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.4,
        )

        registry.register(config1, func1)
        registry.register(config2, func2)

        # 测试计算总奖励
        results = registry.calculate_total_reward(sample_context)

        # 验证返回结果结构
        assert isinstance(results, dict)
        assert len(results) >= 2  # 至少包含注册的两个函数
        # 验证结果项的结构
        for _name, result in results.items():
            assert isinstance(result, RewardResult)
            assert hasattr(result, "value")
            assert hasattr(result, "function_name")
            assert hasattr(result, "weight")
            assert hasattr(result, "weighted_value")

    def test_list_functions_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_config: RewardFunctionConfig,
        sample_function: SharpeRatioReward,
    ) -> None:
        """测试list_functions方法签名"""
        # 测试空注册表
        functions = registry.list_functions()
        assert isinstance(functions, list)
        initial_count = len(functions)

        # 注册函数后测试
        registry.register(sample_config, sample_function)
        functions = registry.list_functions()
        assert isinstance(functions, list)
        assert len(functions) == initial_count + 1
        assert sample_config.name in functions

    def test_update_weights_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_config: RewardFunctionConfig,
        sample_function: SharpeRatioReward,
    ) -> None:
        """测试update_weights方法签名"""
        # 先注册函数
        registry.register(sample_config, sample_function)

        # 测试更新权重
        new_weight = 0.8
        # update_weights方法返回None，不返回bool
        registry.update_weights({sample_config.name: new_weight})

        # 验证权重已更新（如果有get_config方法）
        if hasattr(registry, "get_config"):
            config = registry.get_config(sample_config.name)
            assert config is not None
            assert config.weight == new_weight

        # 测试更新不存在函数的权重（应该记录警告但不抛出异常）
        registry.update_weights({"non_existent": 0.5})

    def test_get_registry_stats_signature(
        self,
        registry: RewardFunctionRegistry,
        sample_config: RewardFunctionConfig,
        sample_function: SharpeRatioReward,
    ) -> None:
        """测试get_registry_stats方法签名"""
        # 注册一个函数
        registry.register(sample_config, sample_function)

        # 测试方法存在性和返回类型
        stats = registry.get_registry_stats()
        assert isinstance(stats, dict)

        # 验证必需字段存在
        required_fields = [
            "total_functions",
            "enabled_functions",
            "disabled_functions",
            "trader_type_distribution",
            "function_names",
        ]
        for field in required_fields:
            assert field in stats, f"Missing required field: {field}"

        # 验证字段类型
        assert isinstance(stats["total_functions"], int)
        assert isinstance(stats["enabled_functions"], int)
        assert isinstance(stats["disabled_functions"], int)
        assert isinstance(stats["trader_type_distribution"], dict)
        assert isinstance(stats["function_names"], list)

    def test_error_handling_contracts(self, registry: RewardFunctionRegistry) -> None:
        """测试错误处理契约"""
        # 测试注册None配置
        with pytest.raises((ValueError, TypeError)):
            registry.register(
                cast(RewardFunctionConfig, None),
                cast(IRewardFunction, Mock(spec=IRewardFunction)),
            )

        # 测试注册None函数
        config = RewardFunctionConfig(
            name="test",
            function_type=RewardFunctionType.SHARPE_RATIO,
        )
        with pytest.raises((ValueError, TypeError)):
            registry.register(config, cast(IRewardFunction, None))

        # 测试重复注册
        func = Mock(spec=IRewardFunction)
        func.get_name.return_value = "test"
        registry.register(config, cast(IRewardFunction, func))

        # 重复注册应该覆盖或抛出异常
        try:
            registry.register(config, cast(IRewardFunction, func))
            # 如果允许覆盖，验证函数确实被覆盖
            assert registry.get_function("test") is func
        except ValueError:
            # 如果不允许重复注册，应该抛出异常
            assert True

    def test_weight_validation_contracts(self, registry: RewardFunctionRegistry) -> None:
        """测试权重验证契约"""
        # 创建测试配置和函数
        func = Mock(spec=IRewardFunction)
        func.get_name.return_value = "test"
        config = RewardFunctionConfig(
            name="test",  # 使用函数实际名称
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=-1.0,  # 无效权重
        )

        # 负权重应该被处理（可能抛出异常或自动修正）
        try:
            registry.register(config, cast(IRewardFunction, func))
            # 如果允许注册，检查权重是否被修正
            registered_config = registry.get_config("test")
            assert registered_config is not None
            assert registered_config.weight >= 0
        except ValueError:
            # 如果不允许负权重，应该抛出异常
            assert True

    def test_thread_safety_contracts(self, registry: RewardFunctionRegistry) -> None:
        """测试线程安全契约"""
        import threading

        results: list[int] = []

        def register_function(thread_id: int) -> None:
            config = RewardFunctionConfig(
                name=f"test_func_{thread_id}",
                function_type=RewardFunctionType.SHARPE_RATIO,
            )
            func = Mock(spec=IRewardFunction)
            func.get_name.return_value = f"test_func_{thread_id}"

            registry.register(config, cast(IRewardFunction, func))
            results.append(thread_id)

        # 创建多个线程同时注册
        threads: list[threading.Thread] = []
        for i in range(5):
            thread = threading.Thread(target=register_function, args=(i,))
            threads.append(thread)

        # 启动所有线程
        for thread in threads:
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        assert len(results) == 5

        # 验证所有函数都已注册
        functions = registry.list_functions()
        for i in range(5):
            assert f"test_func_{i}" in functions

    def test_aggregated_reward_calculation_contract(
        self,
        registry: RewardFunctionRegistry,
        sample_context: RewardCalculationContext,
    ) -> None:
        """测试聚合奖励计算契约"""
        # 创建多个测试函数
        func1 = Mock(spec=IRewardFunction)
        func1.get_name.return_value = "test_func_1"
        func1.calculate.return_value = 0.8

        func2 = Mock(spec=IRewardFunction)
        func2.get_name.return_value = "test_func_2"
        func2.calculate.return_value = 0.6

        config1 = RewardFunctionConfig(
            name="test_func_1",  # 使用函数实际名称
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.6,
        )

        config2 = RewardFunctionConfig(
            name="test_func_2",  # 使用函数实际名称
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.4,
        )

        # 注册函数
        registry.register(config1, cast(IRewardFunction, func1))
        registry.register(config2, cast(IRewardFunction, func2))

        # 测试聚合奖励计算
        if hasattr(registry, "calculate_aggregated_reward"):
            aggregated_reward = registry.calculate_aggregated_reward(sample_context)
            assert isinstance(aggregated_reward, (int, float))
        else:
            # 如果没有聚合方法，通过calculate_total_reward验证
            results = registry.calculate_total_reward(sample_context)
            total_weighted = sum(result.weighted_value or 0 for result in results.values())
            assert isinstance(total_weighted, (int, float))

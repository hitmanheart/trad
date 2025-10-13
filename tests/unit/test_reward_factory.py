"""
奖励函数工厂单元测试

测试RewardFunctionFactory的所有功能，包括创建配置�?创建奖励函数、交易者类型特定函数创建等�?"""

import pytest

from contracts.reward_function_contracts import RewardFunctionConfig, RewardFunctionType
from zcore.enums import TraderType
from zcore.evaluation.reward_factory import RewardFunctionFactory
from zcore.evaluation.reward_functions import (
    MaxDrawdownPenalty,
    RiskAdjustedReturnReward,
    SharpeRatioReward,
    VolatilityPenaltyReward,
    WinRateReward,
)


class TestRewardFunctionFactory:
    """奖励函数工厂测试�?""

    @pytest.fixture
    def factory(self):
        """创建工厂实例"""
        return RewardFunctionFactory()

    def test_create_config_basic(self, factory):
        """测试创建基本配置"""
        config = factory.create_config(
            name="test_config",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )

        assert isinstance(config, RewardFunctionConfig)
        assert config.name == "test_config"
        assert config.function_type == RewardFunctionType.SHARPE_RATIO
        assert config.weight == 0.5
        assert config.parameters == {"risk_free_rate": 0.02}
        assert config.enabled is True  # 默认�?
    def test_create_config_with_all_parameters(self, factory):
        """测试创建包含所有参数的配置"""
        config = factory.create_config(
            name="full_config",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={"threshold": 0.1},
            enabled=False,
            description="Test configuration",
        )

        assert config.name == "full_config"
        assert config.function_type == RewardFunctionType.MAX_DRAWDOWN
        assert config.weight == 0.3
        assert config.parameters == {"threshold": 0.1}
        assert config.enabled is False
        assert config.description == "Test configuration"

    def test_create_config_invalid_weight(self, factory):
        """测试创建无效权重的配�?""
        # 测试负权�?        with pytest.raises(ValueError, match="Weight must be non-negative"):
            factory.create_config(
                name="invalid_weight",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=-0.1,
                parameters={},
            )

        # 测试权重为None
        with pytest.raises(ValueError, match="Weight cannot be None"):
            factory.create_config(
                name="none_weight",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=None,
                parameters={},
            )

    def test_create_config_invalid_name(self, factory):
        """测试创建无效名称的配�?""
        # 测试空名�?        with pytest.raises(ValueError, match="Name cannot be empty"):
            factory.create_config(
                name="", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
            )

        # 测试None名称
        with pytest.raises(ValueError, match="Name cannot be empty"):
            factory.create_config(
                name=None, function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
            )

    def test_create_reward_function_sharpe_ratio(self, factory):
        """测试创建夏普比率奖励函数"""
        config = factory.create_config(
            name="sharpe_test",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )

        reward_func = factory.create_reward_function(config)

        assert isinstance(reward_func, SharpeRatioReward)
        assert reward_func.config == config

    def test_create_reward_function_max_drawdown(self, factory):
        """测试创建最大回撤奖励函�?""
        config = factory.create_config(
            name="drawdown_test",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )

        reward_func = factory.create_reward_function(config)

        assert isinstance(reward_func, MaxDrawdownPenalty)
        assert reward_func.config == config

    def test_create_reward_function_risk_adjusted_return(self, factory):
        """测试创建风险调整收益奖励函数"""
        config = factory.create_config(
            name="risk_adjusted_test",
            function_type=RewardFunctionType.RISK_ADJUSTED_RETURN,
            weight=0.4,
            parameters={"risk_factor": 1.5},
        )

        reward_func = factory.create_reward_function(config)

        assert isinstance(reward_func, RiskAdjustedReturnReward)
        assert reward_func.config == config

    def test_create_reward_function_volatility_penalty(self, factory):
        """测试创建波动率惩罚奖励函�?""
        config = factory.create_config(
            name="volatility_test",
            function_type=RewardFunctionType.VOLATILITY_PENALTY,
            weight=0.2,
            parameters={"penalty_factor": 0.5},
        )

        reward_func = factory.create_reward_function(config)

        assert isinstance(reward_func, VolatilityPenaltyReward)
        assert reward_func.config == config

    def test_create_reward_function_win_rate(self, factory):
        """测试创建胜率奖励函数"""
        config = factory.create_config(
            name="win_rate_test",
            function_type=RewardFunctionType.WIN_RATE,
            weight=0.3,
            parameters={},
        )

        reward_func = factory.create_reward_function(config)

        assert isinstance(reward_func, WinRateReward)
        assert reward_func.config == config

    def test_create_reward_function_unsupported_type(self, factory):
        """测试创建不支持的奖励函数类型"""
        # 创建一个不存在的类型（假设CUSTOM不被支持�?        config = RewardFunctionConfig(
            name="unsupported_test",
            function_type="UNSUPPORTED_TYPE",  # 不存在的类型
            weight=0.5,
            parameters={},
        )

        with pytest.raises(ValueError, match="Unsupported reward function type"):
            factory.create_reward_function(config)

    def test_create_trader_type_rewards_stable(self, factory):
        """测试为稳健型交易者创建奖励函�?""
        rewards = factory.create_trader_type_rewards(TraderType.STABLE)

        assert isinstance(rewards, list)
        assert len(rewards) > 0

        # 验证所有返回的都是奖励函数实例
        for reward in rewards:
            assert hasattr(reward, "calculate")
            assert hasattr(reward, "config")
            assert isinstance(reward.config, RewardFunctionConfig)

        # 稳健型交易者应该包含夏普比率和最大回撤等函数
        function_types = [reward.config.function_type for reward in rewards]
        assert RewardFunctionType.SHARPE_RATIO in function_types
        assert RewardFunctionType.MAX_DRAWDOWN in function_types

    def test_create_trader_type_rewards_trend(self, factory):
        """测试为趋势型交易者创建奖励函�?""
        rewards = factory.create_trader_type_rewards(TraderType.TREND)

        assert isinstance(rewards, list)
        assert len(rewards) > 0

        # 验证所有返回的都是奖励函数实例
        for reward in rewards:
            assert hasattr(reward, "calculate")
            assert hasattr(reward, "config")

        # 趋势型交易者应该有不同的权重配�?        function_types = [reward.config.function_type for reward in rewards]
        assert RewardFunctionType.SHARPE_RATIO in function_types

    def test_create_trader_type_rewards_opportunistic(self, factory):
        """测试为机会型交易者创建奖励函�?""
        rewards = factory.create_trader_type_rewards(TraderType.OPPORTUNISTIC)

        assert isinstance(rewards, list)
        assert len(rewards) > 0

        # 验证所有返回的都是奖励函数实例
        for reward in rewards:
            assert hasattr(reward, "calculate")
            assert hasattr(reward, "config")

        # 机会型交易者应该包含波动率相关的函�?        function_types = [reward.config.function_type for reward in rewards]
        assert RewardFunctionType.VOLATILITY_PENALTY in function_types

    def test_create_trader_type_rewards_different_weights(self, factory):
        """测试不同交易者类型的权重差异"""
        stable_rewards = factory.create_trader_type_rewards(TraderType.STABLE)
        trend_rewards = factory.create_trader_type_rewards(TraderType.TREND)
        opportunistic_rewards = factory.create_trader_type_rewards(TraderType.OPPORTUNISTIC)

        # 获取夏普比率函数的权�?        def get_sharpe_weight(rewards):
            for reward in rewards:
                if reward.config.function_type == RewardFunctionType.SHARPE_RATIO:
                    return reward.config.weight
            return None

        stable_sharpe_weight = get_sharpe_weight(stable_rewards)
        trend_sharpe_weight = get_sharpe_weight(trend_rewards)
        opportunistic_sharpe_weight = get_sharpe_weight(opportunistic_rewards)

        # 验证权重不完全相同（体现差异化）
        weights = [stable_sharpe_weight, trend_sharpe_weight, opportunistic_sharpe_weight]
        weights = [w for w in weights if w is not None]

        if len(weights) > 1:
            # 至少应该有一些差�?            assert not all(w == weights[0] for w in weights)

    def test_create_trader_type_rewards_invalid_type(self, factory):
        """测试创建无效交易者类型的奖励函数"""
        with pytest.raises(ValueError, match="Unsupported trader type"):
            factory.create_trader_type_rewards("INVALID_TYPE")

    def test_create_preset_registry_basic(self, factory):
        """测试创建预设注册�?""
        registry = factory.create_preset_registry()

        # 验证注册表不为空
        assert registry is not None
        assert hasattr(registry, "register")
        assert hasattr(registry, "list_functions")

        # 验证包含预设的奖励函�?        functions = registry.list_functions()
        assert len(functions) > 0

    def test_create_preset_registry_with_trader_types(self, factory):
        """测试为特定交易者类型创建预设注册表"""
        trader_types = [TraderType.STABLE, TraderType.TREND]
        registry = factory.create_preset_registry(trader_types)

        functions = registry.list_functions()
        assert len(functions) > 0

        # 验证包含了指定交易者类型的特定函数
        trader_specific_functions = [
            func_name for func_name in functions 
            if any(trader_type.value.lower() in func_name.lower() for trader_type in trader_types)
        ]
        # 应该至少有交易者类型特定的函数
        assert len(trader_specific_functions) >= len(trader_types)

    def test_create_preset_registry_empty_trader_types(self, factory):
        """测试使用空交易者类型列表创建预设注册表"""
        registry = factory.create_preset_registry([])

        # 应该返回空注册表或包含通用函数的注册表
        functions = registry.list_functions()
        assert isinstance(functions, list)

    def test_get_supported_function_types(self, factory):
        """测试获取支持的函数类�?""
        supported_types = factory.get_supported_function_types()

        assert isinstance(supported_types, list)
        assert len(supported_types) > 0

        # 验证包含基本的函数类�?        assert RewardFunctionType.SHARPE_RATIO in supported_types
        assert RewardFunctionType.MAX_DRAWDOWN in supported_types
        assert RewardFunctionType.RISK_ADJUSTED_RETURN in supported_types
        assert RewardFunctionType.VOLATILITY_PENALTY in supported_types
        assert RewardFunctionType.WIN_RATE in supported_types

    def test_get_default_parameters(self, factory):
        """测试获取默认参数"""
        # 测试夏普比率的默认参�?        sharpe_params = factory.get_default_parameters(RewardFunctionType.SHARPE_RATIO)
        assert isinstance(sharpe_params, dict)
        assert "risk_free_rate" in sharpe_params

        # 测试最大回撤的默认参数
        drawdown_params = factory.get_default_parameters(RewardFunctionType.MAX_DRAWDOWN)
        assert isinstance(drawdown_params, dict)

        # 测试不支持的类型
        with pytest.raises(ValueError, match="Unsupported function type"):
            factory.get_default_parameters("UNSUPPORTED_TYPE")

    def test_validate_config_valid(self, factory):
        """测试验证有效配置"""
        config = factory.create_config(
            name="valid_config",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )

        # 验证应该不抛出异�?        assert factory.validate_config(config) is True

    def test_validate_config_invalid_weight(self, factory):
        """测试验证无效权重的配�?""
        config = RewardFunctionConfig(
            name="invalid_config",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=-0.1,  # 无效权重
            parameters={},
        )

        with pytest.raises(ValueError, match="Weight must be non-negative"):
            factory.validate_config(config)

    def test_validate_config_invalid_name(self, factory):
        """测试验证无效名称的配�?""
        config = RewardFunctionConfig(
            name="",  # 空名�?            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={},
        )

        with pytest.raises(ValueError, match="Name cannot be empty"):
            factory.validate_config(config)

    def test_validate_config_unsupported_type(self, factory):
        """测试验证不支持类型的配置"""
        config = RewardFunctionConfig(
            name="unsupported_config", function_type="UNSUPPORTED_TYPE", weight=0.5, parameters={}
        )

        with pytest.raises(ValueError, match="Unsupported reward function type"):
            factory.validate_config(config)

    def test_create_custom_reward_function(self, factory):
        """测试创建自定义奖励函�?""
        # 创建自定义配�?        custom_config = factory.create_config(
            name="custom_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.8,
            parameters={"risk_free_rate": 0.03, "annualization_factor": 252},
        )

        # 创建奖励函数
        reward_func = factory.create_reward_function(custom_config)

        assert isinstance(reward_func, SharpeRatioReward)
        assert reward_func.config.weight == 0.8
        assert reward_func.config.parameters["risk_free_rate"] == 0.03
        assert reward_func.config.parameters["annualization_factor"] == 252

    def test_factory_thread_safety(self, factory):
        """测试工厂的线程安全�?""
        import threading

        results = []
        errors = []

        def create_reward_function(thread_id):
            try:
                config = factory.create_config(
                    name=f"thread_config_{thread_id}",
                    function_type=RewardFunctionType.SHARPE_RATIO,
                    weight=0.5,
                    parameters={},
                )
                reward_func = factory.create_reward_function(config)
                results.append((thread_id, reward_func))
            except Exception as e:
                errors.append((thread_id, str(e)))

        # 创建多个线程同时创建奖励函数
        threads = []
        for i in range(10):
            thread = threading.Thread(target=create_reward_function, args=(i,))
            threads.append(thread)

        # 启动所有线�?        for thread in threads:
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 10

        # 验证所有创建的函数都是有效�?        for thread_id, reward_func in results:
            assert reward_func is not None
            assert hasattr(reward_func, "calculate")
            assert reward_func.config.name == f"thread_config_{thread_id}"

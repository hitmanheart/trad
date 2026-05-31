"""EnhancedRewardMechanism契约测试

验证EnhancedRewardMechanism的接口签名、字段完整性和错误码约定。确保与契约定义的一致性，防止接口破坏性变更。
"""

from collections.abc import Sequence
from typing import cast

import pytest

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    RewardFunctionConfig,
    RewardFunctionType,
)
from share.types.business_types import TraderType
from zcore.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism
from zcore.evaluation.reward_functions import SharpeRatioReward


class TestEnhancedRewardMechanismContract:
    """EnhancedRewardMechanism契约测试。"""

    @pytest.fixture
    def mechanism(self) -> EnhancedRewardMechanism:
        """创建EnhancedRewardMechanism实例"""
        return EnhancedRewardMechanism()

    @pytest.fixture
    def sample_reward_function(self) -> SharpeRatioReward:
        """创建示例奖励函数"""
        config = RewardFunctionConfig(
            name="test_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        return SharpeRatioReward(config)

    def test_enhanced_reward_mechanism_interface_exists(
        self,
        mechanism: EnhancedRewardMechanism,
    ) -> None:
        """测试EnhancedRewardMechanism接口存在"""
        # 验证核心方法存在
        assert hasattr(mechanism, "add_reward_function")
        assert hasattr(mechanism, "calculate_reward")
        assert hasattr(mechanism, "calculate_total_reward")
        assert hasattr(mechanism, "get_reward_breakdown")
        assert hasattr(mechanism, "enable_new_system")
        assert hasattr(mechanism, "register_reward_function")
        assert hasattr(mechanism, "set_market_environment")

    def test_add_reward_function_signature(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试add_reward_function方法签名"""

        def dummy_func(data: object) -> float:
            return 1.0

        # 测试基本调用
        mechanism.add_reward_function(dummy_func)
        assert len(mechanism.reward_functions) == 1

        # 测试带权重调用
        mechanism.add_reward_function(dummy_func, weight=0.5)
        assert len(mechanism.reward_functions) == 2
        assert mechanism.weights[-1] == 0.5

    def test_register_reward_function_signature(
        self,
        mechanism: EnhancedRewardMechanism,
        sample_reward_function: SharpeRatioReward,
    ) -> None:
        """测试register_reward_function方法签名"""
        # 测试基本调用
        mechanism.register_reward_function(sample_reward_function)
        assert mechanism.registry is not None

        # 验证函数已注册
        registered_functions = mechanism.registry.list_functions()
        assert sample_reward_function.get_name() in registered_functions

    def test_calculate_reward_signature(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试calculate_reward方法签名"""

        def dummy_func(data: object) -> float:
            return 1.0

        mechanism.add_reward_function(dummy_func, weight=1.0)

        # 测试不同参数调用方式
        result1 = mechanism.calculate_reward([0.01, 0.02])
        assert isinstance(result1, (int, float))

        result2 = mechanism.calculate_reward(data=[0.01, 0.02])
        assert isinstance(result2, (int, float))

    def test_calculate_total_reward_signature(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试calculate_total_reward方法签名"""

        def dummy_func(data: object) -> float:
            return 1.0

        mechanism.add_reward_function(dummy_func, weight=1.0)

        # 测试字典参数调用
        metrics = {"returns": [0.01, 0.02], "max_drawdown": 0.1}
        result = mechanism.calculate_total_reward(metrics)
        assert isinstance(result, (int, float))

    def test_get_reward_breakdown_signature(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试get_reward_breakdown方法签名"""

        def dummy_func(data: object) -> float:
            return 1.0

        mechanism.add_reward_function(dummy_func, weight=1.0)

        # 测试分解结果结构
        metrics = {"returns": [0.01, 0.02], "max_drawdown": 0.1}
        breakdown = mechanism.get_reward_breakdown(metrics)

        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        # 验证分解结构包含必要字段
        assert any(key in breakdown for key in ["legacy_system", "new_system"])

    def test_enable_new_system_signature(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试enable_new_system方法签名"""
        # 测试默认参数调用
        mechanism.enable_new_system()
        assert mechanism._use_new_system is True
        assert mechanism.registry is not None

        # 测试带参数调用
        mechanism2 = EnhancedRewardMechanism()
        mechanism2.enable_new_system(preset="aggressive", trader_type=TraderType.TREND)
        assert mechanism2._use_new_system is True
        assert mechanism2.trader_type == TraderType.TREND

    def test_set_market_environment_signature(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试set_market_environment方法签名"""
        environment = {
            "trend_strength": 0.7,
            "volatility": 0.3,
            "liquidity": 0.8,
        }

        # 测试设置市场环境
        mechanism.set_market_environment(environment)
        assert mechanism.market_environment == environment

    def test_error_handling_contracts(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试错误处理契约"""

        # 测试无效权重
        def dummy_func(data: object) -> float:
            return 1.0

        with pytest.raises(ValueError, match="Weight must be non-negative"):
            mechanism.add_reward_function(dummy_func, weight=-1.0)

        # 测试无效奖励函数注册
        try:
            mechanism.register_reward_function(cast(IRewardFunction, None))
            # 如果没有抛出异常，检查是否有合理的处理
            raise AssertionError("Should have raised an exception for None input")
        except (ValueError, TypeError, AttributeError):
            # 抛出异常是期望的行为
            assert True

    def test_hybrid_mode_contracts(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试混合模式契约"""
        # 测试启用混合模式
        mechanism.enable_hybrid_mode(legacy_weight=0.3, new_system_weight=0.7)
        assert mechanism._legacy_weight == 0.3
        assert mechanism._new_system_weight == 0.7

        # 测试权重和不等的错误
        with pytest.raises(ValueError, match="must sum to 1.0"):
            mechanism.enable_hybrid_mode(legacy_weight=0.3, new_system_weight=0.5)

    def test_configuration_contracts(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试配置获取契约"""
        config = mechanism.get_configuration()

        # 验证配置结构
        assert isinstance(config, dict)
        assert "trader_type" in config
        assert "use_new_system" in config
        assert "legacy_functions_count" in config
        assert "new_system_enabled" in config
        assert "hybrid_mode" in config

        # 验证混合模式配置结构
        hybrid_config = config["hybrid_mode"]
        assert "legacy_weight" in hybrid_config
        assert "new_system_weight" in hybrid_config

    def test_thread_safety_contracts(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试线程安全契约"""
        import threading

        def dummy_func(data: object) -> float:
            return 1.0

        mechanism.add_reward_function(dummy_func, weight=1.0)

        results: list[float] = []

        def calculate_reward_thread() -> None:
            metrics = {"returns": [0.01, 0.02]}
            result = mechanism.calculate_total_reward(metrics)
            results.append(result)

        # 创建多个线程同时计算
        threads: list[threading.Thread] = []
        for _ in range(5):
            thread = threading.Thread(target=calculate_reward_thread)
            threads.append(thread)

        # 启动所有线程
        for thread in threads:
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        assert len(results) == 5

    def test_backward_compatibility_contracts(self, mechanism: EnhancedRewardMechanism) -> None:
        """测试向后兼容性契约"""

        # 测试传统接口仍然可用
        def legacy_func(data: Sequence[float]) -> float:
            return sum(data) if data else 0.0

        # 添加传统函数
        mechanism.add_reward_function(legacy_func, weight=1.0)

        # 测试传统计算方式
        result = mechanism.calculate_reward([0.01, 0.02, 0.03])
        assert isinstance(result, (int, float))

        # 测试传统总奖励计算
        metrics = {"returns": [0.01, 0.02]}
        total_reward = mechanism.calculate_total_reward(metrics)
        assert isinstance(total_reward, (int, float))

    def test_new_system_integration_contracts(
        self,
        mechanism: EnhancedRewardMechanism,
        sample_reward_function: SharpeRatioReward,
    ) -> None:
        """测试新系统集成契约"""
        # 启用新系统
        mechanism.enable_new_system()

        # 注册新奖励函数
        mechanism.register_reward_function(sample_reward_function)

        # 测试新系统计算
        metrics = {"returns": [0.01, 0.02], "max_drawdown": 0.1}
        result = mechanism.calculate_total_reward(metrics)
        assert isinstance(result, (int, float))

        # 测试分解功能
        breakdown = mechanism.get_reward_breakdown(metrics)
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "new_system" in breakdown

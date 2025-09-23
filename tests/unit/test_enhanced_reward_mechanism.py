"""
增强版奖励机制单元测试

测试EnhancedRewardMechanism的所有功能，包括向后兼容性、
混合模式、奖励分解等核心功能。
"""

import numpy as np
import pytest

from contracts.reward_function_contracts import (
    RewardFunctionConfig,
    RewardFunctionType,
)
from core.enums import TraderType
from core.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism
from core.evaluation.reward_functions import MaxDrawdownPenalty, SharpeRatioReward


class TestEnhancedRewardMechanism:
    """增强版奖励机制测试类"""

    @pytest.fixture
    def mechanism(self):
        """创建增强版奖励机制实例"""
        return EnhancedRewardMechanism()

    @pytest.fixture
    def sample_reward_function(self):
        """创建示例奖励函数"""
        config = RewardFunctionConfig(
            name="test_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        return SharpeRatioReward(config)

    @pytest.fixture
    def sample_data(self):
        """创建示例数据"""
        return {
            "returns": [0.05, 0.03, -0.02, 0.08, 0.01],
            "prices": [100, 105, 108, 106, 114, 115],
            "volumes": [1000, 1100, 900, 1200, 1050, 980],
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

    def test_initialization(self, mechanism):
        """测试初始化"""
        assert mechanism is not None
        assert hasattr(mechanism, "reward_functions")
        assert hasattr(mechanism, "function_rewards")
        assert len(mechanism.reward_functions) == 0
        assert len(mechanism.function_rewards) == 0

    def test_register_reward_function_success(self, mechanism, sample_reward_function):
        """测试成功注册奖励函数"""
        mechanism.register_reward_function(sample_reward_function)

        # 验证函数已注册
        assert len(mechanism.reward_functions) == 1
        assert sample_reward_function in mechanism.reward_functions

    def test_register_reward_function_duplicate(self, mechanism, sample_reward_function):
        """测试注册重复的奖励函数"""
        # 首次注册
        mechanism.register_reward_function(sample_reward_function)

        # 再次注册相同函数（应该被忽略或替换）
        mechanism.register_reward_function(sample_reward_function)

        # 验证不会重复添加
        assert len(mechanism.reward_functions) == 1

    def test_register_reward_function_invalid(self, mechanism):
        """测试注册无效的奖励函数"""
        with pytest.raises(ValueError, match="Reward function cannot be None"):
            mechanism.register_reward_function(None)

    def test_add_reward_backward_compatibility(self, mechanism):
        """测试向后兼容的添加奖励函数方法"""

        # 测试传统的函数式奖励
        def traditional_reward(data):
            returns = data.get("returns", [])
            if not returns:
                return 0.0
            return np.mean(returns)

        mechanism.add_reward("traditional_func", traditional_reward, weight=0.3)

        # 验证传统函数已添加
        assert "traditional_func" in mechanism.function_rewards
        assert mechanism.function_rewards["traditional_func"]["weight"] == 0.3

    def test_add_reward_invalid_weight(self, mechanism):
        """测试添加无效权重的奖励函数"""

        def dummy_reward(data):
            return 1.0

        with pytest.raises(ValueError, match="Weight must be non-negative"):
            mechanism.add_reward("invalid_weight", dummy_reward, weight=-0.1)

    def test_adjust_weight_success(self, mechanism, sample_reward_function):
        """测试成功调整权重"""
        # 注册函数
        mechanism.register_reward_function(sample_reward_function)

        # 调整权重
        mechanism.adjust_weight(sample_reward_function.config.name, 0.8)

        # 验证权重已调整
        assert sample_reward_function.config.weight == 0.8

    def test_adjust_weight_traditional_function(self, mechanism):
        """测试调整传统函数的权重"""

        def traditional_reward(data):
            return 1.0

        mechanism.add_reward("traditional_func", traditional_reward, weight=0.3)

        # 调整权重
        mechanism.adjust_weight("traditional_func", 0.7)

        # 验证权重已调整
        assert mechanism.function_rewards["traditional_func"]["weight"] == 0.7

    def test_adjust_weight_nonexistent_function(self, mechanism):
        """测试调整不存在函数的权重"""
        with pytest.raises(KeyError, match="not found"):
            mechanism.adjust_weight("nonexistent", 0.5)

    def test_calculate_total_reward_with_new_functions(self, mechanism, sample_data):
        """测试使用新奖励函数计算总奖励"""
        # 注册新奖励函数
        config1 = RewardFunctionConfig(
            name="sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        func1 = SharpeRatioReward(config1)

        config2 = RewardFunctionConfig(
            name="drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        func2 = MaxDrawdownPenalty(config2)

        mechanism.register_reward_function(func1)
        mechanism.register_reward_function(func2)

        # 计算总奖励
        total_reward = mechanism.calculate_total_reward(sample_data)

        # 验证结果
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

    def test_calculate_total_reward_with_traditional_functions(self, mechanism, sample_data):
        """测试使用传统函数计算总奖励"""

        # 添加传统函数
        def simple_return_reward(data):
            returns = data.get("returns", [])
            return sum(returns) if returns else 0.0

        def volatility_penalty(data):
            returns = data.get("returns", [])
            if len(returns) < 2:
                return 0.0
            return -np.std(returns)

        mechanism.add_reward("return_reward", simple_return_reward, weight=0.6)
        mechanism.add_reward("volatility_penalty", volatility_penalty, weight=0.4)

        # 计算总奖励
        total_reward = mechanism.calculate_total_reward(sample_data)

        # 验证结果
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

    def test_calculate_total_reward_mixed_mode(self, mechanism, sample_data):
        """测试混合模式计算总奖励"""
        # 添加新奖励函数
        config = RewardFunctionConfig(
            name="new_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.4,
            parameters={"risk_free_rate": 0.02},
        )
        new_func = SharpeRatioReward(config)
        mechanism.register_reward_function(new_func)

        # 添加传统函数
        def traditional_reward(data):
            returns = data.get("returns", [])
            return np.mean(returns) if returns else 0.0

        mechanism.add_reward("traditional_reward", traditional_reward, weight=0.3)

        # 计算总奖励
        total_reward = mechanism.calculate_total_reward(sample_data)

        # 验证结果
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

    def test_calculate_total_reward_empty_mechanism(self, mechanism, sample_data):
        """测试空机制计算总奖励"""
        total_reward = mechanism.calculate_total_reward(sample_data)

        # 空机制应该返回0
        assert total_reward == 0.0

    def test_get_reward_breakdown_with_new_functions(self, mechanism, sample_data):
        """测试使用新奖励函数获取奖励分解"""
        # 注册新奖励函数
        config1 = RewardFunctionConfig(
            name="sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        func1 = SharpeRatioReward(config1)

        config2 = RewardFunctionConfig(
            name="drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        func2 = MaxDrawdownPenalty(config2)

        mechanism.register_reward_function(func1)
        mechanism.register_reward_function(func2)

        # 获取奖励分解
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # 验证结果
        assert isinstance(breakdown, dict)
        assert "sharpe" in breakdown
        assert "drawdown" in breakdown

        for _name, value in breakdown.items():
            assert isinstance(value, float)
            assert not np.isnan(value)
            assert not np.isinf(value)

    def test_get_reward_breakdown_with_traditional_functions(self, mechanism, sample_data):
        """测试使用传统函数获取奖励分解"""

        # 添加传统函数
        def return_reward(data):
            returns = data.get("returns", [])
            return sum(returns) if returns else 0.0

        def count_reward(data):
            returns = data.get("returns", [])
            return len(returns)

        mechanism.add_reward("return_reward", return_reward, weight=0.6)
        mechanism.add_reward("count_reward", count_reward, weight=0.2)

        # 获取奖励分解
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # 验证结果
        assert isinstance(breakdown, dict)
        assert "return_reward" in breakdown
        assert "count_reward" in breakdown

        for _name, value in breakdown.items():
            assert isinstance(value, float)
            assert not np.isnan(value)
            assert not np.isinf(value)

    def test_get_reward_breakdown_mixed_mode(self, mechanism, sample_data):
        """测试混合模式获取奖励分解"""
        # 添加新奖励函数
        config = RewardFunctionConfig(
            name="new_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.4,
            parameters={"risk_free_rate": 0.02},
        )
        new_func = SharpeRatioReward(config)
        mechanism.register_reward_function(new_func)

        # 添加传统函数
        def traditional_reward(data):
            returns = data.get("returns", [])
            return np.mean(returns) if returns else 0.0

        mechanism.add_reward("traditional_reward", traditional_reward, weight=0.3)

        # 获取奖励分解
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # 验证结果
        assert isinstance(breakdown, dict)
        assert "new_sharpe" in breakdown
        assert "traditional_reward" in breakdown

        for _name, value in breakdown.items():
            assert isinstance(value, float)
            assert not np.isnan(value)
            assert not np.isinf(value)

    def test_get_reward_breakdown_empty_mechanism(self, mechanism, sample_data):
        """测试空机制获取奖励分解"""
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # 空机制应该返回空字典
        assert isinstance(breakdown, dict)
        assert len(breakdown) == 0

    def test_calculate_reward_with_invalid_data(self, mechanism, sample_reward_function):
        """测试使用无效数据计算奖励"""
        mechanism.register_reward_function(sample_reward_function)

        # 测试缺少必需字段的数据
        invalid_data = {
            "returns": [0.05, 0.03],
            # 缺少其他必需字段
        }

        # 应该能处理无效数据（可能返回默认值或抛出异常）
        try:
            total_reward = mechanism.calculate_total_reward(invalid_data)
            # 如果没有抛出异常，验证返回值是有效的
            assert isinstance(total_reward, float)
            assert not np.isnan(total_reward)
            assert not np.isinf(total_reward)
        except (KeyError, ValueError):
            # 抛出异常也是可接受的行为
            pass

    def test_mechanism_with_exception_handling(self, mechanism, sample_data):
        """测试机制的异常处理"""

        # 创建一个会抛出异常的奖励函数
        class FaultyRewardFunction(SharpeRatioReward):
            def calculate(self, context):
                raise ValueError("Simulated calculation error")

        config = RewardFunctionConfig(
            name="faulty", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        faulty_func = FaultyRewardFunction(config)

        # 注册正常函数和异常函数
        normal_config = RewardFunctionConfig(
            name="normal", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        normal_func = SharpeRatioReward(normal_config)

        mechanism.register_reward_function(normal_func)
        mechanism.register_reward_function(faulty_func)

        # 计算奖励（应该能处理异常）
        total_reward = mechanism.calculate_total_reward(sample_data)

        # 验证结果（正常函数应该仍然工作）
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # 获取分解（应该包含正常函数的结果）
        breakdown = mechanism.get_reward_breakdown(sample_data)
        assert "normal" in breakdown
        # faulty函数可能被跳过或有默认值

    def test_weight_normalization(self, mechanism, sample_data):
        """测试权重归一化"""
        # 添加多个函数，权重总和不为1
        config1 = RewardFunctionConfig(
            name="func1",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.8,  # 权重较大
            parameters={},
        )
        func1 = SharpeRatioReward(config1)

        config2 = RewardFunctionConfig(
            name="func2",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.6,  # 权重较大
            parameters={},
        )
        func2 = MaxDrawdownPenalty(config2)

        mechanism.register_reward_function(func1)
        mechanism.register_reward_function(func2)

        # 计算奖励
        total_reward = mechanism.calculate_total_reward(sample_data)
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # 验证结果有效
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # 验证分解结果
        assert len(breakdown) == 2
        for _name, value in breakdown.items():
            assert isinstance(value, float)
            assert not np.isnan(value)
            assert not np.isinf(value)

    def test_mechanism_performance(self, mechanism):
        """测试机制性能"""
        import time

        # 注册多个奖励函数
        for i in range(10):
            config = RewardFunctionConfig(
                name=f"func_{i}",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=0.1,
                parameters={},
            )
            func = SharpeRatioReward(config)
            mechanism.register_reward_function(func)

        # 创建大量数据
        large_data = {
            "returns": np.random.normal(0.01, 0.02, 1000).tolist(),
            "prices": [100 * (1 + sum(np.random.normal(0.01, 0.02, i))) for i in range(1001)],
            "volumes": np.random.randint(500, 2000, 1001).tolist(),
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

        # 测试计算性能
        start_time = time.time()

        total_reward = mechanism.calculate_total_reward(large_data)
        breakdown = mechanism.get_reward_breakdown(large_data)

        end_time = time.time()
        calculation_time = end_time - start_time

        # 验证结果
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)
        assert len(breakdown) == 10
        assert calculation_time < 5.0  # 应该在5秒内完成

        print(f"Performance test completed in {calculation_time:.2f} seconds")

    def test_mechanism_thread_safety(self, mechanism, sample_data):
        """测试机制的线程安全性"""
        import threading

        # 注册一些奖励函数
        for i in range(5):
            config = RewardFunctionConfig(
                name=f"thread_func_{i}",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=0.2,
                parameters={},
            )
            func = SharpeRatioReward(config)
            mechanism.register_reward_function(func)

        results = []
        errors = []

        def calculate_reward(thread_id):
            try:
                total_reward = mechanism.calculate_total_reward(sample_data)
                breakdown = mechanism.get_reward_breakdown(sample_data)
                results.append((thread_id, total_reward, breakdown))
            except Exception as e:
                errors.append((thread_id, str(e)))

        # 创建多个线程同时计算奖励
        threads = []
        for i in range(10):
            thread = threading.Thread(target=calculate_reward, args=(i,))
            threads.append(thread)

        # 启动所有线程
        for thread in threads:
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 10

        # 验证所有结果都是一致的（相同输入应该产生相同输出）
        first_result = results[0]
        for _thread_id, total_reward, breakdown in results:
            assert abs(total_reward - first_result[1]) < 1e-10  # 应该完全相同
            assert len(breakdown) == len(first_result[2])

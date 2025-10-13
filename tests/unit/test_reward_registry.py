"""
奖励函数注册表单元测�?
测试RewardFunctionRegistry的所有功能，包括注册、注销�?获取函数、计算奖励等核心功能�?"""

import numpy as np
import pytest

from contracts.reward_function_contracts import (
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)
from zcore.enums import TraderType
from zcore.evaluation.reward_functions import MaxDrawdownPenalty, SharpeRatioReward
from zcore.evaluation.reward_registry import RewardFunctionRegistry


class TestRewardFunctionRegistry:
    """奖励函数注册表测试类"""

    @pytest.fixture
    def registry(self):
        """创建注册表实�?""
        return RewardFunctionRegistry()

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
    def sample_context(self):
        """创建示例计算上下�?""
        return RewardCalculationContext(
            returns=[0.05, 0.03, -0.02, 0.08, 0.01],
            prices=[100, 105, 108, 106, 114, 115],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={"symbol": "AAPL"},
        )

    def test_register_function_success(self, registry, sample_reward_function):
        """测试成功注册奖励函数"""
        # 注册函数
        registry.register("test_func", sample_reward_function)

        # 验证注册成功
        assert registry.is_registered("test_func")
        assert "test_func" in registry.list_functions()

        # 验证可以获取函数
        retrieved_func = registry.get_function("test_func")
        assert retrieved_func is sample_reward_function

    def test_register_function_duplicate_name(self, registry, sample_reward_function):
        """测试注册重复名称的函�?""
        # 首次注册
        registry.register("duplicate_name", sample_reward_function)

        # 创建另一个函�?        config2 = RewardFunctionConfig(
            name="test_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        another_function = MaxDrawdownPenalty(config2)

        # 尝试用相同名称注册，应该抛出异常
        with pytest.raises(ValueError, match="already registered"):
            registry.register("duplicate_name", another_function)

    def test_register_function_invalid_input(self, registry):
        """测试注册无效输入"""
        # 测试None函数
        with pytest.raises(ValueError, match="cannot be None"):
            registry.register("test", None)

        # 测试空名�?        config = RewardFunctionConfig(
            name="test", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        reward_func = SharpeRatioReward(config)

        with pytest.raises(ValueError, match="cannot be empty"):
            registry.register("", reward_func)

        with pytest.raises(ValueError, match="cannot be empty"):
            registry.register(None, reward_func)

    def test_unregister_function_success(self, registry, sample_reward_function):
        """测试成功注销奖励函数"""
        # 先注�?        registry.register("test_func", sample_reward_function)
        assert registry.is_registered("test_func")

        # 注销
        registry.unregister("test_func")

        # 验证注销成功
        assert not registry.is_registered("test_func")
        assert "test_func" not in registry.list_functions()

        # 尝试获取应该抛出异常
        with pytest.raises(KeyError):
            registry.get_function("test_func")

    def test_unregister_nonexistent_function(self, registry):
        """测试注销不存在的函数"""
        with pytest.raises(KeyError, match="not registered"):
            registry.unregister("nonexistent")

    def test_get_function_success(self, registry, sample_reward_function):
        """测试成功获取奖励函数"""
        registry.register("test_func", sample_reward_function)

        retrieved_func = registry.get_function("test_func")
        assert retrieved_func is sample_reward_function
        assert retrieved_func.config.name == "test_sharpe"

    def test_get_function_nonexistent(self, registry):
        """测试获取不存在的函数"""
        with pytest.raises(KeyError, match="not registered"):
            registry.get_function("nonexistent")

    def test_list_functions_empty(self, registry):
        """测试空注册表的函数列�?""
        functions = registry.list_functions()
        assert isinstance(functions, list)
        assert len(functions) == 0

    def test_list_functions_with_functions(self, registry, sample_reward_function):
        """测试有函数的注册表的函数列表"""
        # 注册多个函数
        registry.register("func1", sample_reward_function)

        config2 = RewardFunctionConfig(
            name="test_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        func2 = MaxDrawdownPenalty(config2)
        registry.register("func2", func2)

        # 获取函数列表
        functions = registry.list_functions()
        assert isinstance(functions, list)
        assert len(functions) == 2
        assert "func1" in functions
        assert "func2" in functions

    def test_is_registered_true(self, registry, sample_reward_function):
        """测试函数已注册的情况"""
        registry.register("test_func", sample_reward_function)
        assert registry.is_registered("test_func") is True

    def test_is_registered_false(self, registry):
        """测试函数未注册的情况"""
        assert registry.is_registered("nonexistent") is False

    def test_calculate_rewards_success(self, registry, sample_reward_function, sample_context):
        """测试成功计算奖励"""
        # 注册函数
        registry.register("test_func", sample_reward_function)

        # 准备数据
        data = {
            "returns": sample_context.returns,
            "prices": sample_context.prices,
            "volumes": sample_context.volumes,
            "trader_type": sample_context.trader_type,
            "risk_free_rate": sample_context.risk_free_rate,
        }

        # 计算奖励
        results = registry.calculate_rewards(data)

        # 验证结果
        assert isinstance(results, dict)
        assert "test_func" in results
        assert isinstance(results["test_func"], RewardResult)
        assert isinstance(results["test_func"].value, float)
        assert not np.isnan(results["test_func"].value)
        assert not np.isinf(results["test_func"].value)

    def test_calculate_rewards_multiple_functions(self, registry, sample_context):
        """测试计算多个奖励函数"""
        # 创建多个奖励函数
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

        # 注册函数
        registry.register("sharpe_func", func1)
        registry.register("drawdown_func", func2)

        # 准备数据
        data = {
            "returns": sample_context.returns,
            "prices": sample_context.prices,
            "volumes": sample_context.volumes,
            "trader_type": sample_context.trader_type,
            "risk_free_rate": sample_context.risk_free_rate,
        }

        # 计算奖励
        results = registry.calculate_rewards(data)

        # 验证结果
        assert len(results) == 2
        assert "sharpe_func" in results
        assert "drawdown_func" in results

        for _func_name, result in results.items():
            assert isinstance(result, RewardResult)
            assert isinstance(result.value, float)
            assert not np.isnan(result.value)
            assert not np.isinf(result.value)

    def test_calculate_rewards_empty_registry(self, registry, sample_context):
        """测试空注册表计算奖励"""
        data = {
            "returns": sample_context.returns,
            "prices": sample_context.prices,
            "volumes": sample_context.volumes,
            "trader_type": sample_context.trader_type,
            "risk_free_rate": sample_context.risk_free_rate,
        }

        results = registry.calculate_rewards(data)

        assert isinstance(results, dict)
        assert len(results) == 0

    def test_calculate_rewards_invalid_data(self, registry, sample_reward_function):
        """测试使用无效数据计算奖励"""
        registry.register("test_func", sample_reward_function)

        # 测试缺少必需字段
        invalid_data = {
            "returns": [0.05, 0.03, -0.02],
            # 缺少其他必需字段
        }

        with pytest.raises((KeyError, ValueError)):
            registry.calculate_rewards(invalid_data)

    def test_calculate_rewards_with_exception_handling(self, registry):
        """测试计算奖励时的异常处理"""

        # 创建一个会抛出异常的奖励函�?        class FaultyRewardFunction(SharpeRatioReward):
            def calculate(self, context):
                raise ValueError("Simulated calculation error")

        config = RewardFunctionConfig(
            name="faulty", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        faulty_func = FaultyRewardFunction(config)

        # 注册正常函数和异常函�?        normal_config = RewardFunctionConfig(
            name="normal", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        normal_func = SharpeRatioReward(normal_config)

        registry.register("normal_func", normal_func)
        registry.register("faulty_func", faulty_func)

        # 准备数据
        data = {
            "returns": [0.05, 0.03, -0.02, 0.08, 0.01],
            "prices": [100, 105, 108, 106, 114, 115],
            "volumes": [1000, 1100, 900, 1200, 1050, 980],
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

        # 计算奖励（应该能处理异常�?        results = registry.calculate_rewards(data)

        # 验证正常函数仍然工作
        assert "normal_func" in results
        assert isinstance(results["normal_func"], RewardResult)

        # 异常函数的处理取决于具体实现
        # 可能被跳过或返回默认�?
    def test_clear_registry(self, registry, sample_reward_function):
        """测试清空注册�?""
        # 注册一些函�?        registry.register("func1", sample_reward_function)

        config2 = RewardFunctionConfig(
            name="test2", function_type=RewardFunctionType.MAX_DRAWDOWN, weight=0.3, parameters={}
        )
        func2 = MaxDrawdownPenalty(config2)
        registry.register("func2", func2)

        # 验证函数已注�?        assert len(registry.list_functions()) == 2

        # 清空注册�?        registry.clear()

        # 验证注册表已清空
        assert len(registry.list_functions()) == 0
        assert not registry.is_registered("func1")
        assert not registry.is_registered("func2")

    def test_get_function_count(self, registry, sample_reward_function):
        """测试获取函数数量"""
        # 初始�?
        assert registry.get_function_count() == 0

        # 注册一个函�?        registry.register("func1", sample_reward_function)
        assert registry.get_function_count() == 1

        # 注册另一个函�?        config2 = RewardFunctionConfig(
            name="test2", function_type=RewardFunctionType.MAX_DRAWDOWN, weight=0.3, parameters={}
        )
        func2 = MaxDrawdownPenalty(config2)
        registry.register("func2", func2)
        assert registry.get_function_count() == 2

        # 注销一个函�?        registry.unregister("func1")
        assert registry.get_function_count() == 1

    def test_registry_thread_safety(self, registry, sample_reward_function):
        """测试注册表的线程安全�?""
        import threading

        results = []
        errors = []

        def register_function(thread_id):
            try:
                config = RewardFunctionConfig(
                    name=f"thread_func_{thread_id}",
                    function_type=RewardFunctionType.SHARPE_RATIO,
                    weight=0.5,
                    parameters={},
                )
                func = SharpeRatioReward(config)
                registry.register(f"func_{thread_id}", func)
                results.append(thread_id)
            except Exception as e:
                errors.append((thread_id, str(e)))

        # 创建多个线程同时注册函数
        threads = []
        for i in range(10):
            thread = threading.Thread(target=register_function, args=(i,))
            threads.append(thread)

        # 启动所有线�?        for thread in threads:
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 10
        assert registry.get_function_count() == 10

        # 验证所有函数都正确注册
        for i in range(10):
            assert registry.is_registered(f"func_{i}")

    def test_registry_memory_usage(self, registry):
        """测试注册表的内存使用"""
        import gc

        # 注册大量函数
        for i in range(100):
            config = RewardFunctionConfig(
                name=f"memory_test_{i}",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=0.5,
                parameters={},
            )
            func = SharpeRatioReward(config)
            registry.register(f"func_{i}", func)

        # 验证所有函数都注册�?        assert registry.get_function_count() == 100

        # 清空注册�?        registry.clear()

        # 强制垃圾回收
        gc.collect()

        # 验证注册表已清空
        assert registry.get_function_count() == 0

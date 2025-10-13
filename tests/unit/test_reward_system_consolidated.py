"""增强奖励系统测试套件

该测试套件专门测试EnhancedRewardMechanism的功能，
确保新奖励系统的稳定性和完整性�?
测试覆盖�?- 基础功能测试（初始化、添加函数、计算奖励）
- 新系统特性测试（奖励函数注册、类型特定奖励）
- 性能测试（基准测试）
- 异常处理测试
- 边界条件测试
"""

import time

import pytest

from zcore.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism


class TestEnhancedRewardSystemConsolidated:
    """增强奖励系统测试�?""

    @pytest.fixture
    def reward_mechanism(self):
        """奖励机制fixture，只使用EnhancedRewardMechanism"""
        return EnhancedRewardMechanism()

    @pytest.fixture
    def sample_data(self):
        """测试数据fixture"""
        return {
            "returns": [0.01, 0.02, -0.01, 0.03],
            "prices": [100, 101, 102, 101, 104],
            "volume": [1000, 1200, 800, 1500],
            "timestamp": "2024-01-01"
        }

    @pytest.fixture
    def simple_func(self):
        """简单奖励函数fixture"""
        def reward_func(data):
            returns = data.get("returns", [])
            return sum(returns) if returns else 0.0
        return reward_func

    # ========== 基础功能测试 ==========

    def test_initialization(self, reward_mechanism):
        """测试初始�?""
        assert hasattr(reward_mechanism, 'reward_functions')
        assert hasattr(reward_mechanism, 'calculate_reward')
        assert hasattr(reward_mechanism, 'calculate_total_reward')
        assert hasattr(reward_mechanism, 'weights')
        assert hasattr(reward_mechanism, 'market_environment')

    def test_add_reward_function_basic(self, reward_mechanism, simple_func):
        """测试添加奖励函数的基本功�?""
        initial_count = len(reward_mechanism.reward_functions)
        reward_mechanism.add_reward_function(simple_func, weight=0.5)
        assert len(reward_mechanism.reward_functions) == initial_count + 1

    def test_calculate_reward_empty_mechanism(self, reward_mechanism, sample_data):
        """测试空机制的奖励计算"""
        result = reward_mechanism.calculate_total_reward(sample_data)
        assert result == 0.0

    def test_multiple_reward_functions(self, reward_mechanism, sample_data):
        """测试多个奖励函数"""
        def risk_adjusted_return_func(returns):
            return 0.1
        
        def sharpe_ratio_func(returns):
            return 0.2
        
        reward_mechanism.add_reward_function(risk_adjusted_return_func, weight=0.3)
        reward_mechanism.add_reward_function(sharpe_ratio_func, weight=0.7)
        
        # 确保sample_data包含returns字段
        test_data = sample_data.copy()
        test_data["returns"] = [0.01, 0.02, -0.01, 0.03]
        
        result = reward_mechanism.calculate_total_reward(test_data)
        expected = 0.1 * 0.3 + 0.2 * 0.7
        assert abs(result - expected) < 1e-6

    # ========== 异常处理测试 ==========

    def test_invalid_weight(self, reward_mechanism, simple_func):
        """测试无效权重"""
        with pytest.raises(ValueError):
            reward_mechanism.add_reward_function(simple_func, weight=-1.0)

    def test_none_function(self, reward_mechanism):
        """测试None函数"""
        with pytest.raises((TypeError, AttributeError)):
            reward_mechanism.add_reward_function(None, weight=1.0)

    def test_invalid_data_type(self, reward_mechanism, simple_func):
        """测试无效数据类型"""
        reward_mechanism.add_reward_function(simple_func, weight=1.0)
        
        # 测试非字典数�?        result = reward_mechanism.calculate_total_reward("invalid_data")
        assert isinstance(result, (int, float))

    # ========== 边界条件测试 ==========

    def test_zero_weight(self, reward_mechanism, simple_func):
        """测试零权�?""
        reward_mechanism.add_reward_function(simple_func, weight=0.0)
        result = reward_mechanism.calculate_total_reward({"returns": [0.1, 0.2]})
        assert result == 0.0

    def test_empty_data(self, reward_mechanism, simple_func):
        """测试空数�?""
        reward_mechanism.add_reward_function(simple_func, weight=1.0)
        result = reward_mechanism.calculate_total_reward({})
        assert result == 0.0

    def test_large_number_of_functions(self, reward_mechanism):
        """测试大量奖励函数"""
        for i in range(100):
            def func(data, i=i):
                return i * 0.001
            reward_mechanism.add_reward_function(func, weight=0.01)
        
        result = reward_mechanism.calculate_total_reward({"returns": [0.01]})
        assert isinstance(result, (int, float))
        assert not (result != result)  # Check for NaN

    # ========== 性能测试 ==========

    def test_performance_benchmark(self, reward_mechanism):
        """测试性能基准"""
        # 添加多个奖励函数
        for i in range(10):
            def func(data, i=i):
                returns = data.get("returns", [])
                return sum(returns) * (i + 1) * 0.1
            reward_mechanism.add_reward_function(func, weight=0.1)
        
        sample_data = {
            "returns": [0.01] * 1000,
            "prices": list(range(1000)),
            "volume": [1000] * 1000
        }
        
        # 测试计算时间
        start_time = time.time()
        for _ in range(100):
            reward_mechanism.calculate_total_reward(sample_data)
        end_time = time.time()
        
        # 应该在合理时间内完成
        assert end_time - start_time < 5.0  # 5秒内完成100次计�?
    # ========== 新系统特性测�?==========

    def test_enhanced_features(self, reward_mechanism):
        """测试增强功能"""
        # 测试新系统启�?        reward_mechanism.enable_new_system()
        assert reward_mechanism._use_new_system is True
        
        # 测试奖励分解功能
        def simple_reward(data):
            return 0.5
        
        reward_mechanism.add_reward_function(simple_reward)
        breakdown = reward_mechanism.get_reward_breakdown({"returns": [0.01, 0.02]})
        
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "legacy_system" in breakdown

    def test_market_environment_setting(self, reward_mechanism):
        """测试市场环境设置"""
        env = {"volatility": "high", "trend": "bullish"}
        reward_mechanism.set_market_environment(env)
        assert reward_mechanism.market_environment == env

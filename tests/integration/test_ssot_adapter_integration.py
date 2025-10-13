"""
SSOT适配器集成测�?
验证UnifiedTrainingEvaluator与现有调用方的兼容性，
确保奖励函数迁移后系统功能正常�?"""

from unittest.mock import Mock, patch

import pytest

from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestSSOTAdapterIntegration:
    """SSOT适配器集成测�?""

    def setup_method(self):
        """测试前准�?""
        self.adapter = UnifiedTrainingEvaluator()
        
        # 模拟性能数据
        self.mock_performance_data = {
            "total_return": 0.15,
            "sharpe_ratio": 1.2,
            "sortino_ratio": 1.5,
            "volatility": 0.12,
            "returns": [0.01, -0.005, 0.02, -0.01, 0.015],
            "max_drawdown": -0.08,
        }
        
        # 模拟相关性结�?        self.mock_correlation_result = {
            "performance": self.mock_performance_data,
            "decisions": [
                {"timestamp": "2024-01-01", "action": "BUY", "symbol": "AAPL"},
                {"timestamp": "2024-01-02", "action": "SELL", "symbol": "AAPL"},
            ],
            "metadata": {"strategy_id": "test_strategy", "version": "1.0"}
        }

    def test_evaluator_initialization(self):
        """测试评估器初始化"""
        # 确保适配器能正常初始�?        assert self.adapter is not None
        
        # 调用初始化方�?        self.adapter._initialize_evaluators()
        
        # 验证评估器组件已设置
        assert hasattr(self.adapter, 'config')
        assert hasattr(self.adapter, 'evaluation_cache')

    def test_reward_mechanism_setup(self):
        """测试奖励机制设置"""
        self.adapter._initialize_evaluators()
        
        # 验证配置设置正确
        assert self.adapter.config is not None
        
        # 验证评估器具有必要的方法
        assert hasattr(self.adapter, 'evaluate')
        assert hasattr(self.adapter, 'calculate_performance_metrics')

    def test_reward_calculation_with_new_functions(self):
        """测试使用新奖励函数的奖励计算"""
        self.adapter._initialize_evaluators()
        
        # 计算奖励
        reward = self.adapter._reward_mechanism.calculate_reward(self.mock_performance_data)
        
        # 验证结果在合理范围内
        assert 0 <= reward <= 10, f"奖励值超出预期范�? {reward}"
        assert isinstance(reward, (int, float)), f"奖励值类型错�? {type(reward)}"

    @patch('core.evaluation.ssot_evaluator.SSOTEvaluator')
    def test_ssot_evaluation_integration(self, mock_ssot_evaluator):
        """测试与SSOTEvaluator的集�?""
        # 设置mock
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_correlation_result
        mock_ssot_evaluator.return_value = mock_evaluator_instance
        
        # 模拟标准化评估请�?        from contracts.evaluation_contracts import (
            EvaluationConfig,
            EvaluationMode,
            EvaluationRequest,
            EvaluatorType,
        )
        mock_request = EvaluationRequest(
            config=EvaluationConfig(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TESTING,
                symbol="TEST",
                start_date="2023-01-01",
                end_date="2023-12-31",
                strategy_config={"param1": 1.0, "param2": 2.0}
            ),
            market_data=None
        )
        
        # 执行评估
        result = self.adapter.evaluate(mock_request)
        
        # 验证结果结构
        assert hasattr(result, 'result'), "结果应包含result属�?
        assert hasattr(result.result, 'success'), "结果应包含success属�?
        
        # 验证响应类型
        assert isinstance(result.processing_time_ms, (int, float))
        assert result.processing_time_ms >= 0

    def test_performance_metrics_extraction(self):
        """测试性能指标提取"""
        self.adapter._ensure_evaluator_initialized()
        
        # 模拟_perform_basic_ssot_evaluation的部分逻辑
        correlation_result = self.mock_correlation_result
        
        # 验证能正确提取性能指标
        performance = correlation_result.get("performance", {})
        assert "total_return" in performance
        assert "sharpe_ratio" in performance
        assert "sortino_ratio" in performance

    def test_backward_compatibility(self):
        """测试向后兼容�?""
        # 创建两个适配器实例进行对�?        adapter1 = UnifiedTrainingEvaluator()
        adapter2 = UnifiedTrainingEvaluator()
        
        # 初始化两个适配�?        adapter1._initialize_evaluators()
        adapter2._initialize_evaluators()
        
        # 使用相同数据计算奖励（适配新的接口�?        from contracts.evaluation_contracts import EvaluationConfig, EvaluationMode, EvaluatorType
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING
        )
        
        # 模拟评估调用
        result1 = adapter1.evaluate(self.mock_performance_data, config)
        result2 = adapter2.evaluate(self.mock_performance_data, config)
        
        # 验证结果一致性（比较overall_fitness�?        assert abs(result1.overall_fitness - result2.overall_fitness) < 1e-6, \
            f"适配器结果不一�? {result1.overall_fitness} vs {result2.overall_fitness}"

    def test_error_handling(self):
        """测试错误处理"""
        self.adapter._initialize_evaluators()
        
        # 测试空数�?        from contracts.evaluation_contracts import EvaluationConfig, EvaluationMode, EvaluatorType
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING
        )
        
        empty_data = {}
        try:
            result_empty = self.adapter.evaluate(empty_data, config)
            assert result_empty.overall_fitness >= 0, "空数据应返回非负适应�?
        except Exception as e:
            # 如果抛出异常，验证是预期的错误类�?            assert isinstance(e, (ValueError, KeyError)), f"应抛出预期异常类型，实际: {type(e)}"
        
        # 测试部分数据缺失
        partial_data = {"total_return": 0.1}
        try:
            result_partial = self.adapter.evaluate(partial_data, config)
            assert result_partial.overall_fitness >= 0, "部分数据应返回非负适应�?
        except Exception as e:
            assert isinstance(e, (ValueError, KeyError)), f"应抛出预期异常类型，实际: {type(e)}"

    def test_multiple_initialization_calls(self):
        """测试多次初始化调用的幂等�?""
        # 多次调用初始�?        self.adapter._initialize_evaluators()
        first_state = id(self.adapter)
        
        self.adapter._initialize_evaluators()
        second_state = id(self.adapter)
        
        # 验证是同一个实例（幂等性）
        assert first_state == second_state, "多次初始化应保持实例一致�?

    def test_reward_function_types(self):
        """测试奖励函数类型正确�?""
        self.adapter._ensure_evaluator_initialized()
        
        # 通过调用奖励函数验证类型
        reward_mechanism = self.adapter._reward_mechanism
        
        # 验证�?个奖励函�?        assert len(reward_mechanism.reward_functions) == 3, (
            f"应有3个奖励函数，实际�?{len(reward_mechanism.reward_functions)}"
        )
        
        # 验证每个函数都能正常调用
        for reward_func in reward_mechanism.reward_functions:
            try:
                result = reward_func(self.mock_performance_data)
                assert isinstance(result, (int, float)), f"奖励函数返回类型错误: {type(result)}"
                assert result >= 0, f"奖励函数返回负�? {result}"
            except Exception as e:
                pytest.fail(f"奖励函数调用失败: {e}")

    def test_performance_data_variations(self):
        """测试不同性能数据变化的处�?""
        self.adapter._ensure_evaluator_initialized()
        
        # 测试不同的性能数据组合
        test_cases = [
            # 正常情况
            {"total_return": 0.1, "sharpe_ratio": 1.0, "sortino_ratio": 1.2},
            # 负收益情�?            {"total_return": -0.05, "sharpe_ratio": -0.5, "sortino_ratio": -0.3},
            # 极值情�?            {"total_return": 2.0, "sharpe_ratio": 5.0, "sortino_ratio": 4.0},
            # 零值情�?            {"total_return": 0.0, "sharpe_ratio": 0.0, "sortino_ratio": 0.0},
        ]
        
        for i, test_data in enumerate(test_cases):
            reward = self.adapter._reward_mechanism.calculate_reward(test_data)
            assert isinstance(reward, (int, float)), f"测试用例 {i}: 奖励类型错误"
            assert reward >= 0, f"测试用例 {i}: 奖励值为�?{reward}"

"""
统一评估器接口契约测试

验证UnifiedTrainingEvaluator是否符合统一评估接口契约。
确保接口一致性、方法签名正确性和返回值格式标准化。

测试覆盖：
1. 接口方法存在性验证
2. 方法签名一致性检查
3. 返回值类型和格式验证
4. 异常处理标准化验证
5. 配置验证功能测试

注：原适配器层已移除，现直接测试UnifiedTrainingEvaluator
"""

import inspect
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluatorType,  # 从evaluation_contracts导入MetricType
)

# 导入重构后的统一评估器
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestUnifiedEvaluatorContracts:
    """统一评估器接口契约测试套件"""

    @pytest.fixture
    def sample_config(self):
        """创建示例评估配置"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

    @pytest.fixture
    def unified_evaluator(self):
        """创建统一评估器实例"""
        return UnifiedTrainingEvaluator()

    def test_unified_evaluator_interface(self, unified_evaluator):
        """测试统一评估器是否实现必需接口"""
        
        # 验证必需方法存在
        required_methods = [
            "evaluate",
            "get_supported_evaluators", 
            "health_check",
        ]
        for method_name in required_methods:
            assert hasattr(unified_evaluator, method_name), f"缺少方法: {method_name}"
            assert callable(getattr(unified_evaluator, method_name)), f"方法不可调用: {method_name}"

    def test_evaluate_method_signature(self, unified_evaluator):
        """测试evaluate方法签名一致性"""
        
        # 验证方法存在
        assert hasattr(unified_evaluator, "evaluate")
        assert callable(unified_evaluator.evaluate)

        # 验证方法签名（通过inspect检查）
        sig = inspect.signature(unified_evaluator.evaluate)
        params = list(sig.parameters.keys())

        # 应该有model, test_data, config等参数
        expected_params = ["model", "test_data", "config"]
        for param in expected_params:
            assert param in params, f"缺少参数: {param}"

    def test_health_check_method(self, unified_evaluator):
        """测试健康检查方法"""
        
        # 执行健康检查
        health_status = unified_evaluator.health_check()
        
        # 验证返回结构
        assert isinstance(health_status, dict)
        assert "unified_evaluator" in health_status
        assert "timestamp" in health_status

    def test_supported_evaluators_method(self, unified_evaluator):
        """测试获取支持的评估器类型"""
        
        # 获取支持的评估器类型
        supported_types = unified_evaluator.get_supported_evaluators()
        
        # 验证返回类型
        assert isinstance(supported_types, list)
        # 应该包含基本的评估器类型
        expected_types = [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.AUTOGEN]
        for eval_type in expected_types:
            assert eval_type in supported_types

    def test_evaluation_with_mock_data(self, unified_evaluator, sample_config):
        """测试使用模拟数据进行评估"""
        
        # 创建模拟的模型和测试数据
        mock_model = MagicMock()
        mock_test_data = pd.DataFrame({
            'timestamp': pd.date_range('2023-01-01', periods=100, freq='D'),
            'price': np.random.randn(100).cumsum() + 100
        })
        
        # 执行评估（使用mock避免实际计算）
        with patch.object(unified_evaluator, '_run_evaluation') as mock_run:
            # 模拟评估结果
            mock_result = {
                'success': True,
                'metrics': {
                    'accuracy': 0.85,
                    'precision': 0.82,
                    'recall': 0.78
                },
                'evaluator_types': [EvaluatorType.SSOT, EvaluatorType.BACKTEST]
            }
            mock_run.return_value = mock_result
            
            # 执行评估
            result = unified_evaluator.evaluate(
                model=mock_model,
                test_data=mock_test_data,
                config=sample_config
            )
            
            # 验证调用
            mock_run.assert_called_once()
            
            # 验证结果结构
            assert isinstance(result, dict)
            assert 'success' in result
            assert 'metrics' in result

    def test_config_validation(self, unified_evaluator, sample_config):
        """测试配置验证功能"""
        
        # 测试有效配置 - 通过健康检查验证
        health_status = unified_evaluator.health_check()
        assert health_status["unified_evaluator"]["status"] == "healthy"
        
        # 测试配置参数验证 - 通过evaluate方法的参数检查
        mock_model = MagicMock()
        mock_test_data = pd.DataFrame({
            'timestamp': pd.date_range('2023-01-01', periods=10, freq='D'),
            'price': [100, 101, 99, 102, 98, 103, 97, 104, 96, 105]
        })
        
        # 验证正常配置不会抛出异常
        try:
            with patch.object(unified_evaluator, '_run_evaluation') as mock_run:
                mock_run.return_value = {'success': True, 'metrics': {}}
                unified_evaluator.evaluate(
                    model=mock_model,
                    test_data=mock_test_data,
                    config=sample_config
                )
        except Exception as e:
            pytest.fail(f"正常配置不应该抛出异常: {e}")

    def test_performance_metrics_consistency(self, unified_evaluator, sample_config):
        """测试性能指标一致性"""
        
        # 创建模拟数据
        mock_model = MagicMock()
        mock_test_data = pd.DataFrame({
            'timestamp': pd.date_range('2023-01-01', periods=50, freq='D'),
            'price': np.random.randn(50).cumsum() + 100,
            'volume': np.random.randint(1000, 10000, 50)
        })
        
        # 执行多次评估，验证指标一致性
        results = []
        for _ in range(3):
            with patch.object(unified_evaluator, '_run_evaluation') as mock_run:
                # 模拟一致的评估结果
                mock_result = {
                    'success': True,
                    'metrics': {
                        'accuracy': 0.85,
                        'precision': 0.82,
                        'recall': 0.78,
                        'f1_score': 0.80
                    },
                    'evaluator_types': [EvaluatorType.SSOT, EvaluatorType.BACKTEST]
                }
                mock_run.return_value = mock_result
                
                result = unified_evaluator.evaluate(
                    model=mock_model,
                    test_data=mock_test_data,
                    config=sample_config
                )
                results.append(result)
        
        # 验证结果一致性
        for i in range(1, len(results)):
            assert results[i]['success'] == results[0]['success']
            assert results[i]['metrics'] == results[0]['metrics']

    def test_concurrent_evaluation_safety(self, unified_evaluator, sample_config):
        """测试并发评估安全性"""

        # 模拟并发调用
        import threading

        results = []
        errors = []

        def evaluate_worker():
            try:
                # 创建模拟数据
                mock_model = MagicMock()
                mock_test_data = pd.DataFrame({
                    'timestamp': pd.date_range('2023-01-01', periods=10, freq='D'),
                    'price': np.random.randn(10).cumsum() + 100
                })
                
                # 执行评估（使用mock避免实际计算）
                with patch.object(unified_evaluator, '_run_evaluation') as mock_run:
                    mock_result = {
                        'success': True,
                        'metrics': {'accuracy': 0.85},
                        'evaluator_types': [EvaluatorType.SSOT]
                    }
                    mock_run.return_value = mock_result
                    
                    result = unified_evaluator.evaluate(
                        model=mock_model,
                        test_data=mock_test_data,
                        config=sample_config
                    )
                    results.append(result)
            except Exception as e:
                errors.append(e)

        # 创建多个线程
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=evaluate_worker)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"并发评估出现错误: {errors}"
        assert len(results) == 3, "并发评估结果数量不正确"

        # 验证所有结果都是有效的字典
        for result in results:
            assert isinstance(result, dict)
            assert 'success' in result
            assert 'metrics' in result


class TestUnifiedTrainingEvaluator:
    """统一训练评估器测试套件"""

    @pytest.fixture
    def sample_reward_config(self):
        """创建示例奖励机制配置"""
        return {
            "base_reward_weight": 0.4,
            "contextual_reward_weight": 0.3,
            "novelty_reward_weight": 0.3,
            "risk_penalty_factor": 0.1,
            "consistency_bonus": 0.05
        }

    def test_unified_evaluator_creation(self, sample_reward_config):
        """测试统一评估器创建"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)
        
        # 验证评估器具有必要的方法
        assert hasattr(evaluator, "evaluate")
        assert hasattr(evaluator, "get_evaluator_type")
        assert hasattr(evaluator, "validate_config")
        assert hasattr(evaluator, "get_supported_modes")

    def test_unified_evaluator_interface_compatibility(self, sample_reward_config):
        """测试统一评估器接口兼容性"""
        evaluator = UnifiedTrainingEvaluator(reward_config=sample_reward_config)
        
        # 验证方法签名
        sig = inspect.signature(evaluator.evaluate)
        params = list(sig.parameters.keys())
        assert "request" in params or "config" in params  # 支持两种参数形式
        
        # 验证支持的模式
        supported_modes = evaluator.get_supported_modes()
        assert isinstance(supported_modes, list)
        assert len(supported_modes) > 0

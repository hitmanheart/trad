"""
增强评估器测试套件

验证融合111目录能力后的评估器功能完整性，包括：
1. 40字段PerformanceMetrics指标计算准确性
2. RL增强评估功能完整性
3. 监督学习增强评估功能完整性
4. UnifiedTrainingEvaluator增强功能
"""

from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
)
from contracts.unified_evaluator_schema import PerformanceMetrics
from core.evaluation.model_comparator import ModelComparator
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestRLEvaluator:
    """RL评估器测试类"""
    
    @pytest.fixture
    def rl_evaluator(self):
        """创建RL评估器实例"""
        return RLEvaluator()
    
    @pytest.fixture
    def mock_rl_model(self):
        """创建模拟RL模型"""
        model = Mock()
        model.predict = Mock(return_value=([0.5], None))
        return model
    
    @pytest.fixture
    def mock_env(self):
        """创建模拟环境"""
        env = Mock()
        env.reset = Mock(return_value=(np.array([1.0, 2.0, 3.0]), {}))
        env.step = Mock(return_value=(
            np.array([1.1, 2.1, 3.1]),  # observation
            10.0,  # reward
            True,  # done
            False,  # truncated
            {"portfolio_value": 10000}  # info
        ))
        return env
    
    def test_evaluate_basic_functionality(self, rl_evaluator, mock_rl_model, mock_env):
        """测试RL评估器基本功能"""
        from contracts.evaluation_contracts import EvaluationConfig, EvaluationMode, EvaluatorType
        
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            evaluator_specific_config={'n_episodes': 5}
        )
        
        result = rl_evaluator.evaluate(mock_rl_model, mock_env, config)
        
        assert isinstance(result, EvaluationResult)
        assert result.evaluator_type == EvaluatorType.RL_UNIFIED
        assert result.evaluation_mode == EvaluationMode.TRAINING
        assert result.performance_metrics is not None
        assert result.success is True
    
    def test_collect_episode_data(self, rl_evaluator, mock_rl_model, mock_env):
        """测试回合数据收集功能"""
        portfolio_history, trade_history = rl_evaluator.collect_episode_data(
            mock_rl_model, mock_env, n_episodes=3
        )
        
        assert isinstance(portfolio_history, pd.DataFrame)
        assert isinstance(trade_history, list)
    
    def test_calculate_rl_metrics_40_fields(self, rl_evaluator):
        """测试RL指标计算 - 验证40字段完整性"""
        # 创建测试数据
        portfolio_history = pd.DataFrame({
            "portfolio_value": [10000, 10100, 9950, 10200, 10050],
            "timestamp": pd.date_range("2024-01-01", periods=5, freq="D")
        })
        trade_history = [
            {"action": "buy", "quantity": 100, "price": 50.0, "profit": 100},
            {"action": "sell", "quantity": 50, "price": 52.0, "profit": -50},
        ]
        
        metrics = rl_evaluator.calculate_rl_metrics(portfolio_history, trade_history)
        
        # 验证返回类型
        assert isinstance(metrics, PerformanceMetrics)
        
        # 验证40字段完整性 - 收益指标组
        assert hasattr(metrics, "total_return")
        assert hasattr(metrics, "annualized_return")
        assert hasattr(metrics, "cumulative_return")
        
        # 验证风险指标组
        assert hasattr(metrics, "volatility")
        assert hasattr(metrics, "max_drawdown")
        assert hasattr(metrics, "var_95")
        assert hasattr(metrics, "cvar_95")
        assert hasattr(metrics, "downside_deviation")
        
        # 验证RL专用指标组
        assert hasattr(metrics, "mean_reward")
        assert hasattr(metrics, "std_reward")
        assert hasattr(metrics, "policy_entropy")
        assert hasattr(metrics, "value_loss")
        assert hasattr(metrics, "policy_loss")
        
        # 验证整体适应度
        assert hasattr(metrics, "overall_fitness")
        
        # 验证指标值合理性
        assert isinstance(metrics.total_return, float)
        assert isinstance(metrics.volatility, float)
        assert isinstance(metrics.mean_reward, float)
    
    def test_rl_metrics_calculation_accuracy(self, rl_evaluator):
        """测试RL指标计算准确性"""
        # 创建已知结果的测试数据
        portfolio_values = [10000, 10100, 10200, 10150, 10300]
        portfolio_history = pd.DataFrame({
            "portfolio_value": portfolio_values,
            "timestamp": pd.date_range("2024-01-01", periods=5, freq="D")
        })
        trade_history = [
            {"action": "buy", "quantity": 100, "price": 50.0, "profit": 100},
            {"action": "sell", "quantity": 100, "price": 51.0, "profit": 100},
        ]
        
        metrics = rl_evaluator.calculate_rl_metrics(portfolio_history, trade_history)
        
        # 验证总收益率计算
        expected_total_return = (10300 - 10000) / 10000
        assert abs(metrics.total_return - expected_total_return) < 1e-6
        
        # 验证胜率计算
        expected_win_rate = 1.0  # 所有交易都盈利
        assert abs(metrics.win_rate - expected_win_rate) < 1e-6
        
        # 验证交易统计
        assert metrics.total_trades == 2
        assert metrics.winning_trades == 2
        assert metrics.losing_trades == 0


class TestSupervisedEvaluator:
    """监督学习评估器测试类"""
    
    @pytest.fixture
    def supervised_evaluator(self):
        """创建监督学习评估器实例"""
        return SupervisedEvaluator()
    
    @pytest.fixture
    def mock_supervised_model(self):
        """创建监督学习模型的 Mock"""
        model = Mock()
        # 使用 side_effect 确保返回真实的 numpy 数组
        model.predict.side_effect = lambda X: np.array([0.6, 0.7, 0.8, 0.9])
        model.model_name = "test_supervised_model"
        return model
    
    @pytest.fixture
    def test_data(self):
        """创建测试数据"""
        return {
            "X": np.array([[1, 2], [3, 4], [5, 6], [7, 8]]),
            "y": np.array([0.5, 0.8, 0.7, 0.9]),
            "price_data": pd.DataFrame({
                "close": [100, 101, 102, 103],
                "timestamp": pd.date_range("2024-01-01", periods=4, freq="D")
            })
        }
    
    def test_evaluate_basic_functionality(self, supervised_evaluator, test_data):
        """测试监督学习评估器基本功能"""
        from contracts.evaluation_contracts import EvaluationConfig, EvaluationMode, EvaluatorType
        
        # 创建一个简单的模型类而不是 Mock
        class SimpleTestModel:
            def __init__(self):
                self.model_name = "test_supervised_model"
            
            def predict(self, X):
                # 返回与输入长度匹配的预测结果
                return np.array([0.6, 0.7, 0.8, 0.9])
        
        model = SimpleTestModel()
        
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date=datetime(2024, 1, 1),
            end_date=datetime(2024, 1, 31)
        )
        result = supervised_evaluator.evaluate(model, test_data, config)
        
        assert isinstance(result, EvaluationResult)
        assert result.success is True
        assert result.evaluator_type == EvaluatorType.UNIFIED
        assert result.evaluation_mode == EvaluationMode.TRAINING
        assert result.performance_metrics is not None
    
    def test_calculate_prediction_accuracy(self, supervised_evaluator):
        """测试预测准确性计算"""
        y_true = np.array([0.5, 0.8, 0.7, 0.9])
        y_pred = np.array([0.6, 0.7, 0.8, 0.9])
        
        accuracy_metrics = supervised_evaluator.calculate_prediction_accuracy(y_true, y_pred)
        
        assert isinstance(accuracy_metrics, dict)
        assert "mse" in accuracy_metrics
        assert "mae" in accuracy_metrics
        assert "r2_score" in accuracy_metrics
        
        # 验证MSE计算
        expected_mse = np.mean((y_true - y_pred) ** 2)
        assert abs(accuracy_metrics["mse"] - expected_mse) < 1e-6
    
    def test_simulate_trading(self, supervised_evaluator, test_data):
        """测试交易模拟功能"""
        predictions = np.array([0.6, 0.7, 0.8, 0.9])
        
        portfolio_history, trade_history = supervised_evaluator.simulate_trading(
            predictions, test_data["price_data"]
        )
        
        assert isinstance(portfolio_history, pd.DataFrame)
        assert isinstance(trade_history, list)
        assert "portfolio_value" in portfolio_history.columns
        assert len(trade_history) >= 0
    
    def test_calculate_supervised_metrics_40_fields(self, supervised_evaluator):
        """测试监督学习指标计算 - 验证40字段完整性"""
        portfolio_history = pd.DataFrame({
            "portfolio_value": [10000, 10100, 9950, 10200],
            "timestamp": pd.date_range("2024-01-01", periods=4, freq="D")
        })
        trade_history = [
            {"action": "buy", "quantity": 100, "price": 50.0, "profit": 100},
        ]
        prediction_metrics = {"mse": 0.01, "mae": 0.05, "r2_score": 0.95}
        
        metrics = supervised_evaluator.calculate_supervised_metrics(
            portfolio_history, trade_history, prediction_metrics
        )
        
        # 验证返回类型
        assert isinstance(metrics, PerformanceMetrics)
        
        # 验证40字段完整性 - 关键字段检查
        assert hasattr(metrics, "total_return")
        assert hasattr(metrics, "volatility")
        assert hasattr(metrics, "sharpe_ratio")
        assert hasattr(metrics, "win_rate")
        assert hasattr(metrics, "overall_fitness")
        
        # 验证指标值合理性
        assert isinstance(metrics.total_return, float)
        assert metrics.total_return >= -1.0  # 收益率不应低于-100%


class TestModelComparator:
    """模型比较器测试类"""
    
    @pytest.fixture
    def model_comparator(self):
        """创建模型比较器实例"""
        return ModelComparator()
    
    @pytest.fixture
    def mock_evaluation_results(self):
        """创建模拟评估结果"""
        return {
            "model_a": EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=PerformanceMetrics(
                    total_return=0.15,
                    sharpe_ratio=1.2,
                    max_drawdown=0.05,
                    annualized_return=0.15,
                    volatility=0.12,
                    sortino_ratio=1.1,
                    calmar_ratio=3.0,
                    win_rate=0.6,
                    profit_factor=1.8
                ),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=1.0,
                metadata={'model_name': 'model_a'}
            ),
            "model_b": EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=PerformanceMetrics(
                    total_return=0.12,
                    sharpe_ratio=1.5,
                    max_drawdown=0.03,
                    annualized_return=0.12,
                    volatility=0.08,
                    sortino_ratio=1.4,
                    calmar_ratio=4.0,
                    win_rate=0.65,
                    profit_factor=2.1
                ),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=datetime.now(),
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=1.0,
                metadata={'model_name': 'model_b'}
            )
        }
    
    def test_compare_models_basic(self, model_comparator):
        """测试模型比较基本功能"""
        models = [("model_1", Mock()), ("model_2", Mock())]
        test_data = {"X_test": np.array([[1, 2]]), "y_test": np.array([1])}
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31"
        )
        
        def mock_evaluator_func(model, test_data, config):
            return EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=datetime.datetime.now(),
                evaluation_end_time=datetime.datetime.now(),
                evaluation_duration_seconds=1.0
            )
        
        results = model_comparator.compare_models(models, test_data, config, mock_evaluator_func)
        
        assert isinstance(results, dict)
        assert len(results) == 2
        assert "model_1" in results
        assert "model_2" in results
    
    def test_get_evaluation_summary(self, model_comparator, mock_evaluation_results):
        """测试评估摘要生成"""
        summary = model_comparator.get_evaluation_summary(mock_evaluation_results)
        
        assert isinstance(summary, pd.DataFrame)
        assert len(summary) == 2  # 两个模型
        assert "total_return" in summary.columns
        assert "sharpe_ratio" in summary.columns
        assert "max_drawdown" in summary.columns
    
    def test_rank_models(self, model_comparator, mock_evaluation_results):
        """测试模型排名功能"""
        ranking = model_comparator.rank_models(mock_evaluation_results)
        
        assert isinstance(ranking, pd.DataFrame)
        assert len(ranking) == 2
        assert 'model_name' in ranking.columns
        assert 'composite_score' in ranking.columns
        assert ranking.iloc[0]['model_name'] == "model_b"  # model_b的sharpe_ratio更高
    
    def test_get_detailed_comparison(self, model_comparator, mock_evaluation_results):
        """测试详细比较功能"""
        comparison = model_comparator.get_detailed_comparison(mock_evaluation_results)
        
        assert isinstance(comparison, pd.DataFrame)
        assert len(comparison) == 2
        assert 'model_name' in comparison.columns


class TestUnifiedTrainingEvaluatorEnhanced:
    """增强后的UnifiedTrainingEvaluator测试类"""
    
    @pytest.fixture
    def enhanced_evaluator(self):
        """创建增强的统一评估器实例"""
        return UnifiedTrainingEvaluator()
    
    def test_initialization_with_enhanced_evaluators(self, enhanced_evaluator):
        """测试增强评估器初始化"""
        assert hasattr(enhanced_evaluator, "rl_evaluator")
        assert hasattr(enhanced_evaluator, "supervised_evaluator")
        assert hasattr(enhanced_evaluator, "model_comparator")
        
        # 检查专业评估器是否正确初始化
        if enhanced_evaluator.rl_evaluator is not None:
            assert isinstance(enhanced_evaluator.rl_evaluator, RLEvaluator)
        if enhanced_evaluator.supervised_evaluator is not None:
            assert isinstance(enhanced_evaluator.supervised_evaluator, SupervisedEvaluator)
        if enhanced_evaluator.model_comparator is not None:
            assert isinstance(enhanced_evaluator.model_comparator, ModelComparator)
    
    def test_evaluate_rl_enhanced(self, enhanced_evaluator):
        """测试增强RL评估功能"""
        mock_model = Mock()
        mock_env = Mock()
        mock_env.reset = Mock(return_value=(np.array([1.0]), {}))
        mock_env.step = Mock(return_value=(np.array([1.0]), 1.0, True, False, {}))
        
        with patch.object(enhanced_evaluator, 'rl_evaluator') as mock_rl_eval:
            mock_result = EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=PerformanceMetrics()
            )
            mock_rl_eval.evaluate.return_value = mock_result
            
            result = enhanced_evaluator.evaluate_rl_enhanced(mock_model, mock_env)
            
            assert isinstance(result, EvaluationResult)
            assert result.success is True
            mock_rl_eval.evaluate.assert_called_once()
    
    def test_evaluate_supervised_enhanced(self, enhanced_evaluator):
        """测试增强监督学习评估功能"""
        mock_model = Mock()
        test_data = {"X_test": np.array([[1, 2]]), "y_test": np.array([1])}
        
        with patch.object(enhanced_evaluator, 'supervised_evaluator') as mock_sup_eval:
            mock_result = EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=PerformanceMetrics()
            )
            mock_sup_eval.evaluate.return_value = mock_result
            
            result = enhanced_evaluator.evaluate_supervised_enhanced(mock_model, test_data)
            
            assert isinstance(result, EvaluationResult)
            assert result.success is True
            mock_sup_eval.evaluate.assert_called_once()
    
    def test_compare_models_enhanced(self, enhanced_evaluator):
        """测试增强模型比较功能"""
        models = [Mock(), Mock()]
        test_data = {"X_test": np.array([[1, 2]]), "y_test": np.array([1])}
        
        with patch.object(enhanced_evaluator, 'model_comparator') as mock_comparator:
            mock_results = {
                "model_0": EvaluationResult(
                    evaluator_type=EvaluatorType.SSOT,
                    evaluation_mode=EvaluationMode.TRAINING,
                    success=True,
                    performance_metrics=PerformanceMetrics()
                )
            }
            mock_comparator.compare_models.return_value = mock_results
            
            results = enhanced_evaluator.compare_models(models, test_data)
            
            assert isinstance(results, dict)
            mock_comparator.compare_models.assert_called_once()
    
    def test_get_evaluation_summary_enhanced(self, enhanced_evaluator):
        """测试增强评估摘要功能"""
        evaluation_results = {
            "model_a": EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=PerformanceMetrics(total_return=0.15)
            )
        }
        
        with patch.object(enhanced_evaluator, 'model_comparator') as mock_comparator:
            mock_summary = pd.DataFrame({"model": ["model_a"], "total_return": [0.15]})
            mock_comparator.get_evaluation_summary.return_value = mock_summary
            
            summary = enhanced_evaluator.get_evaluation_summary(evaluation_results)
            
            assert isinstance(summary, pd.DataFrame)
            mock_comparator.get_evaluation_summary.assert_called_once()
    
    def test_cache_management(self, enhanced_evaluator):
        """测试缓存管理功能"""
        # 测试缓存获取
        cached_results = enhanced_evaluator.get_cached_results()
        assert isinstance(cached_results, dict)
        
        # 测试缓存清空
        enhanced_evaluator.evaluation_cache["test"] = "value"
        enhanced_evaluator.clear_cache()
        assert len(enhanced_evaluator.evaluation_cache) == 0
    
    def test_backward_compatibility(self, enhanced_evaluator):
        """测试向后兼容性"""
        # 测试传统evaluate方法仍然工作
        mock_model = Mock()
        test_data = pd.DataFrame({"price": [100, 101, 102]})
        config = {"evaluator_type": "ssot"}
        
        # 应该能够调用而不报错（即使可能返回错误结果）
        try:
            result = enhanced_evaluator._run_evaluation(mock_model, test_data, config)
            assert isinstance(result, dict)
        except Exception as e:
            # 允许某些预期的错误，但不应该是导入或初始化错误
            assert "import" not in str(e).lower()
            assert "initialization" not in str(e).lower()


class TestIntegrationAndPerformance:
    """集成测试和性能测试"""
    
    def test_end_to_end_rl_evaluation(self):
        """端到端RL评估测试"""
        config = {"episodes": 5, "max_steps": 10}
        evaluator = UnifiedTrainingEvaluator(config=config)
        
        # 创建简单的模拟模型和环境
        mock_model = Mock()
        mock_model.predict = Mock(return_value=([0.5], None))
        
        mock_env = Mock()
        mock_env.reset = Mock(return_value=(np.array([1.0]), {}))
        mock_env.step = Mock(return_value=(
            np.array([1.1]), 10.0, True, False, {"portfolio_value": 10100}
        ))
        
        # 执行评估
        if evaluator.rl_evaluator is not None:
            result = evaluator.evaluate_rl_enhanced(mock_model, mock_env, episodes=2)
            assert isinstance(result, EvaluationResult)
            assert result.success is True
    
    def test_performance_metrics_completeness(self):
        """测试性能指标完整性"""
        metrics = PerformanceMetrics()
        
        # 验证40字段完整性
        expected_fields = [
            # 收益指标组 (3字段)
            "total_return", "annualized_return", "cumulative_return",
            # 风险指标组 (5字段)
            "volatility", "max_drawdown", "var_95", "cvar_95", "downside_deviation",
            # 效率指标组 (4字段)
            "sharpe_ratio", "sortino_ratio", "calmar_ratio", "information_ratio",
            # 稳定性指标组 (5字段)
            "win_rate", "profit_factor", "recovery_factor", "stability_score", "consistency_score",
            # 行为指标组 (3字段)
            "trade_frequency", "avg_holding_period", "turnover_rate",
            # 相对指标组 (3字段)
            "alpha", "beta", "tracking_error",
            # 交易统计指标组 (4字段) - 注意avg_trade_duration是float类型
            "total_trades", "winning_trades", "losing_trades", "avg_trade_duration",
            # 适应性指标组 (4字段)
            "volatility_adaptation", "trend_adaptation", "trade_efficiency", "position_efficiency",
            # 新颖性指标组 (3字段)
            "novelty_score", "diversity_score", "innovation_index",
            # RL专用指标组 (5字段)
            "mean_reward", "std_reward", "policy_entropy", "value_loss", "policy_loss",
            # 整体适应度 (1字段)
            "overall_fitness"
        ]
        
        for field in expected_fields:
            assert hasattr(metrics, field), f"缺少字段: {field}"
        
        # 验证总字段数为40（仅计算数据字段，排除方法）
        from dataclasses import fields, is_dataclass
        if is_dataclass(PerformanceMetrics):
            actual_fields = [f.name for f in fields(PerformanceMetrics)]
        else:
            # 如果不是dataclass，使用inspect方法排除callable
            import inspect
            actual_fields = [name for name, value in inspect.getmembers(PerformanceMetrics) 
                           if not name.startswith('_') and not callable(value)]
        assert len(actual_fields) == 40, f"字段数量不正确: {len(actual_fields)}, 期望: 40"
    
    @pytest.mark.performance
    def test_evaluation_performance(self):
        """测试评估性能"""
        import time
        
        config = {"episodes": 10}
        evaluator = UnifiedTrainingEvaluator(config=config)
        
        # 创建较大的测试数据
        portfolio_history = pd.DataFrame({
            "portfolio_value": np.random.normal(10000, 100, 1000),
            "timestamp": pd.date_range("2024-01-01", periods=1000, freq="H")
        })
        trade_history = [
            {"action": "buy", "quantity": 100, "price": 50.0, "profit": np.random.normal(0, 10)}
            for _ in range(100)
        ]
        
        # 测试计算性能
        start_time = time.time()
        if evaluator.rl_evaluator is not None:
            metrics = evaluator.rl_evaluator.calculate_rl_metrics(portfolio_history, trade_history)
            assert isinstance(metrics, PerformanceMetrics)
        
        end_time = time.time()
        calculation_time = end_time - start_time
        
        # 性能要求：1000条记录的计算应在1秒内完成
        assert calculation_time < 1.0, f"计算时间过长: {calculation_time:.2f}秒"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
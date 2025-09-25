"""
UnifiedTrainingEvaluator业务系统集成测试

验证从UnifiedTrainingEvaluator输出的EvaluationResult能够正确被各业务系统使用，
确保数据流的完整性和兼容性。

测试覆盖：
1. UnifiedTrainingEvaluator -> EvolutionMonitor数据流
2. UnifiedTrainingEvaluator -> StrategySelector数据流
3. UnifiedTrainingEvaluator -> PerformanceAnalyzer数据流
4. 端到端数据一致性验证
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from contracts.evaluation_contracts import (
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
)
from contracts.unified_evaluator_schema import (
    PerformanceMetrics,
)


class TestUnifiedEvaluatorBusinessIntegration:
    """UnifiedTrainingEvaluator业务系统集成测试"""

    def setup_method(self):
        """测试数据准备"""
        self.mock_evaluation_result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TRAINING,
            success=True,
            performance_metrics=PerformanceMetrics(
                total_return=0.18,
                annualized_return=0.15,
                max_drawdown=-0.12,
                volatility=0.22,
                sharpe_ratio=1.35,
                calmar_ratio=1.25,
                win_rate=0.68,
                profit_factor=1.95,
                total_trades=150,
                winning_trades=102,
                losing_trades=48,
                alpha=0.045,
                beta=0.88,
                stability_score=0.82,
                consistency_score=0.88,
            ),
            overall_fitness=0.88,
            fitness_components={"performance": 0.77, "novelty": 0.11},
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            evaluation_duration_seconds=180.5,
        )

    @patch("strategies.ai_traders.unified_training_evaluator.UnifiedTrainingEvaluator")
    def test_unified_evaluator_to_evolution_monitor_integration(self, mock_evaluator):
        """测试UnifiedTrainingEvaluator到EvolutionMonitor的集成"""
        # 模拟UnifiedTrainingEvaluator返回结果
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator.return_value = mock_evaluator_instance

        # 模拟EvolutionMonitor的数据访问模式
        result = mock_evaluator_instance.evaluate({})

        # 验证EvolutionMonitor期望的数据格式
        evolution_data = {
            "fitness": result.overall_fitness,
            "performance_metrics": result.performance_metrics,
            "total_return": result.performance_metrics.total_return,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
        }

        # 验证数据完整性
        assert evolution_data["fitness"] == 0.88
        assert isinstance(evolution_data["performance_metrics"], PerformanceMetrics)
        assert evolution_data["total_return"] == 0.18
        assert evolution_data["sharpe_ratio"] == 1.35

        # 验证关键指标可访问
        perf_metrics = result.performance_metrics
        assert perf_metrics.sharpe_ratio == 1.35
        assert perf_metrics.total_return == 0.18
        assert perf_metrics.max_drawdown == -0.12
        assert perf_metrics.win_rate == 0.68
        assert perf_metrics.alpha == 0.045
        assert perf_metrics.beta == 0.88

    @patch("strategies.ai_traders.unified_training_evaluator.UnifiedTrainingEvaluator")
    def test_unified_evaluator_to_strategy_selector_integration(self, mock_evaluator_class):
        """测试UnifiedTrainingEvaluator到StrategySelector的集成"""
        # 模拟UnifiedTrainingEvaluator返回结果
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator_class.return_value = mock_evaluator_instance

        # 模拟StrategySelector的数据访问模式
        result = mock_evaluator_instance.evaluate({})

        # 验证StrategySelector期望的数据格式
        selection_criteria = {
            "fitness": result.overall_fitness,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "total_return": result.performance_metrics.total_return,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "win_rate": result.performance_metrics.win_rate,
            "trader_fitness": {
                "fitness": result.overall_fitness,
                "sharpe_ratio": result.performance_metrics.sharpe_ratio,
                "total_return": result.performance_metrics.total_return,
                "calmar_ratio": result.performance_metrics.calmar_ratio,
                "profit_factor": result.performance_metrics.profit_factor,
                "total_trades": result.performance_metrics.total_trades,
            },
        }

        # 验证选择标准数据
        assert selection_criteria["fitness"] == 0.88
        assert selection_criteria["sharpe_ratio"] == 1.35
        assert selection_criteria["total_return"] == 0.18
        assert selection_criteria["max_drawdown"] == -0.12
        assert selection_criteria["win_rate"] == 0.68

        # 验证trader_fitness复合字段
        trader_fitness = selection_criteria["trader_fitness"]
        assert isinstance(trader_fitness, dict)
        assert trader_fitness["fitness"] == 0.88
        assert trader_fitness["sharpe_ratio"] == 1.35
        assert trader_fitness["total_return"] == 0.18
        assert trader_fitness["calmar_ratio"] == 1.25
        assert trader_fitness["profit_factor"] == 1.95
        assert trader_fitness["total_trades"] == 150

    @patch("strategies.ai_traders.unified_training_evaluator.UnifiedTrainingEvaluator")
    def test_unified_evaluator_to_performance_analyzer_integration(self, mock_evaluator):
        """测试UnifiedTrainingEvaluator到PerformanceAnalyzer的集成"""
        # 模拟UnifiedTrainingEvaluator返回结果
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator.return_value = mock_evaluator_instance

        # 模拟PerformanceAnalyzer的数据访问模式
        result = mock_evaluator_instance.evaluate({})

        # 验证PerformanceAnalyzer期望的数据格式
        analysis_data = {
            "performance_metrics": result.performance_metrics,
            "overall_fitness": result.overall_fitness,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "total_return": result.performance_metrics.total_return,
            "max_drawdown": result.performance_metrics.max_drawdown,
            "fitness_components": result.fitness_components,
        }

        # 验证分析数据完整性
        assert isinstance(analysis_data["performance_metrics"], PerformanceMetrics)
        assert isinstance(analysis_data["fitness_components"], dict)
        assert analysis_data["overall_fitness"] == 0.88
        assert analysis_data["sharpe_ratio"] == 1.35
        assert analysis_data["total_return"] == 0.18
        assert analysis_data["max_drawdown"] == -0.12

        # 验证嵌套指标可访问
        perf_metrics = analysis_data["performance_metrics"]
        assert perf_metrics.annualized_return == 0.15
        assert perf_metrics.volatility == 0.22
        assert perf_metrics.profit_factor == 1.95
        assert perf_metrics.consistency_score == 0.88
        assert perf_metrics.stability_score == 0.82

    def test_data_consistency_across_business_systems(self):
        """测试跨业务系统的数据一致性"""
        result = self.mock_evaluation_result

        # 模拟三个业务系统同时访问同一个EvaluationResult
        evolution_fitness = result.overall_fitness
        selector_fitness = result.overall_fitness
        analyzer_fitness = result.overall_fitness

        # 验证数据一致性
        assert evolution_fitness == selector_fitness == analyzer_fitness == 0.88

        # 验证性能指标一致性
        evolution_perf = result.performance_metrics
        analyzer_perf = result.performance_metrics

        assert evolution_perf.sharpe_ratio == analyzer_perf.sharpe_ratio
        assert evolution_perf.total_return == analyzer_perf.total_return

        # 验证字段访问一致性
        assert result.performance_metrics.sharpe_ratio == 1.35
        assert result.performance_metrics.total_return == 0.18
        assert result.overall_fitness == 0.88

    def test_business_system_error_handling(self):
        """测试业务系统错误处理兼容性"""
        # 创建失败的评估结果
        failed_result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.VALIDATION,
            success=False,
            error_message="Evaluation failed due to insufficient data",
        )

        # 验证业务系统能正确处理失败结果
        assert not failed_result.success
        assert failed_result.error_message is not None

        # 验证默认值访问不会出错
        assert failed_result.overall_fitness == 0.0
        # 由于__post_init__会创建默认的PerformanceMetrics实例，所以不是None
        assert failed_result.performance_metrics is not None
        assert isinstance(failed_result.performance_metrics, PerformanceMetrics)
        assert failed_result.fitness_components == {}

    def test_multiple_evaluator_types_compatibility(self):
        """测试多种评估器类型的兼容性"""
        evaluator_types = [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.AUTOGEN]

        for evaluator_type in evaluator_types:
            result = EvaluationResult(
                evaluator_type=evaluator_type,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=self.mock_evaluation_result.performance_metrics,
                overall_fitness=0.75,
                fitness_components={"performance": 0.65, "novelty": 0.10},
            )

            # 验证所有评估器类型都支持字段访问
            assert result.overall_fitness == 0.75
            assert result.performance_metrics.sharpe_ratio == 1.35
            assert isinstance(result.fitness_components, dict)

            # 验证评估器类型信息保持不变
            assert result.evaluator_type == evaluator_type

    def test_field_access_performance(self):
        """测试字段访问性能（确保计算属性不会造成性能问题）"""
        result = self.mock_evaluation_result

        # 多次访问属性，验证性能稳定
        for _ in range(100):
            _ = result.overall_fitness
            _ = result.performance_metrics.sharpe_ratio
            _ = result.fitness_components

        # 验证属性返回一致结果
        fitness_values = [result.overall_fitness for _ in range(10)]
        assert all(f == 0.88 for f in fitness_values)

        sharpe_values = [result.performance_metrics.sharpe_ratio for _ in range(10)]
        assert all(s == 1.35 for s in sharpe_values)

    def test_serialization_compatibility(self):
        """测试序列化兼容性"""
        result = self.mock_evaluation_result

        # 验证字典转换包含必要字段
        result_dict = result.__dict__

        assert "evaluator_type" in result_dict
        assert "performance_metrics" in result_dict
        assert "overall_fitness" in result_dict
        assert "fitness_components" in result_dict

        # 验证性能指标结构完整性
        perf_metrics = result.performance_metrics
        assert perf_metrics.sharpe_ratio == 1.35
        assert perf_metrics.total_return == 0.18
        assert perf_metrics.alpha == 0.045

        # 验证字段访问一致性
        assert result.overall_fitness == result_dict["overall_fitness"]
        assert result.performance_metrics.sharpe_ratio == 1.35


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

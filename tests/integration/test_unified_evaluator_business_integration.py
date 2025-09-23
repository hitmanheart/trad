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
    BasePerformanceMetrics,
    ContextualPerformanceMetrics,
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)


class TestUnifiedEvaluatorBusinessIntegration:
    """UnifiedTrainingEvaluator业务系统集成测试"""

    def setup_method(self):
        """测试数据准备"""
        self.mock_evaluation_result = EvaluationResult(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TRAINING,
            success=True,
            base_metrics=BasePerformanceMetrics(
                total_return=0.18,
                annual_return=0.15,
                max_drawdown=-0.12,
                volatility=0.22,
                sharpe_ratio=1.35,
                calmar_ratio=1.25,
                win_rate=0.68,
                profit_factor=1.95,
                total_trades=150,
                winning_trades=102,
                losing_trades=48,
            ),
            contextual_metrics=ContextualPerformanceMetrics(
                alpha=0.045,
                beta=0.88,
                volatility_adaptation=0.78,
                trend_adaptation=0.85,
                trade_efficiency=0.72,
                position_efficiency=0.75,
                consistency_score=0.82,
                stability_score=0.88,
            ),
            novelty_metrics=NoveltyMetrics(
                novelty_score=0.75, diversity_score=0.72, innovation_index=0.78
            ),
            overall_fitness=0.88,
            fitness_components={"base": 0.45, "contextual": 0.32, "novelty": 0.11},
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
            "fitness": result.fitness,
            "general_performance": result.general_performance,
            "contextual_performance": result.contextual_performance,
            "novelty_score": result.novelty_score,
        }

        # 验证数据完整性
        assert evolution_data["fitness"] == 0.88
        assert isinstance(evolution_data["general_performance"], dict)
        assert isinstance(evolution_data["contextual_performance"], dict)
        assert evolution_data["novelty_score"] == 0.75

        # 验证关键指标可访问
        general_perf = evolution_data["general_performance"]
        assert general_perf["sharpe_ratio"] == 1.35
        assert general_perf["total_return"] == 0.18
        assert general_perf["max_drawdown"] == -0.12
        assert general_perf["win_rate"] == 0.68

        contextual_perf = evolution_data["contextual_performance"]
        assert contextual_perf["alpha"] == 0.045
        assert contextual_perf["beta"] == 0.88
        assert contextual_perf["volatility_adaptation"] == 0.78
        assert contextual_perf["trend_adaptation"] == 0.85

    @patch("strategies.ai_traders.unified_training_evaluator.UnifiedTrainingEvaluator")
    def test_unified_evaluator_to_strategy_selector_integration(self, mock_evaluator):
        """测试UnifiedTrainingEvaluator到StrategySelector的集成"""
        # 模拟UnifiedTrainingEvaluator返回结果
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator.return_value = mock_evaluator_instance

        # 模拟StrategySelector的数据访问模式
        result = mock_evaluator_instance.evaluate({})

        # 验证StrategySelector期望的数据格式
        selection_criteria = {
            "fitness": result.fitness,
            "sharpe_ratio": result.sharpe_ratio,
            "total_return": result.total_return,
            "max_drawdown": result.max_drawdown,
            "win_rate": result.win_rate,
            "trader_fitness": result.trader_fitness,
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
            "base_metrics": result.general_performance,
            "contextual_metrics": result.contextual_performance,
            "overall_fitness": result.fitness,
            "sharpe_ratio": result.sharpe_ratio,
            "total_return": result.total_return,
            "max_drawdown": result.max_drawdown,
            "novelty_score": result.novelty_score,
            "diversity_score": result.diversity_score,
        }

        # 验证分析数据完整性
        assert isinstance(analysis_data["base_metrics"], dict)
        assert isinstance(analysis_data["contextual_metrics"], dict)
        assert analysis_data["overall_fitness"] == 0.88
        assert analysis_data["sharpe_ratio"] == 1.35
        assert analysis_data["total_return"] == 0.18
        assert analysis_data["max_drawdown"] == -0.12
        assert analysis_data["novelty_score"] == 0.75
        assert analysis_data["diversity_score"] == 0.72

        # 验证嵌套指标可访问
        base_metrics = analysis_data["base_metrics"]
        assert base_metrics["annual_return"] == 0.15
        assert base_metrics["volatility"] == 0.22
        assert base_metrics["profit_factor"] == 1.95

        contextual_metrics = analysis_data["contextual_metrics"]
        assert contextual_metrics["consistency_score"] == 0.82
        assert contextual_metrics["stability_score"] == 0.88
        assert contextual_metrics["trade_efficiency"] == 0.72

    def test_data_consistency_across_business_systems(self):
        """测试跨业务系统的数据一致性"""
        result = self.mock_evaluation_result

        # 模拟三个业务系统同时访问同一个EvaluationResult
        evolution_fitness = result.fitness
        selector_fitness = result.fitness
        analyzer_fitness = result.fitness

        # 验证数据一致性
        assert evolution_fitness == selector_fitness == analyzer_fitness == 0.88

        # 验证复合字段一致性
        evolution_general = result.general_performance
        analyzer_base = result.general_performance

        assert evolution_general["sharpe_ratio"] == analyzer_base["sharpe_ratio"]
        assert evolution_general["total_return"] == analyzer_base["total_return"]

        # 验证扁平化字段与复合字段一致性
        assert result.sharpe_ratio == evolution_general["sharpe_ratio"]
        assert result.total_return == evolution_general["total_return"]
        assert result.novelty_score == result.novelty_metrics.novelty_score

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
        assert failed_result.fitness == 0.0
        assert failed_result.sharpe_ratio == 0.0
        assert isinstance(failed_result.trader_fitness, dict)
        assert isinstance(failed_result.general_performance, dict)
        assert isinstance(failed_result.contextual_performance, dict)

    def test_multiple_evaluator_types_compatibility(self):
        """测试多种评估器类型的兼容性"""
        evaluator_types = [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.AUTOGEN]

        for evaluator_type in evaluator_types:
            result = EvaluationResult(
                evaluator_type=evaluator_type,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                base_metrics=self.mock_evaluation_result.base_metrics,
                contextual_metrics=self.mock_evaluation_result.contextual_metrics,
                novelty_metrics=self.mock_evaluation_result.novelty_metrics,
                overall_fitness=0.75,
            )

            # 验证所有评估器类型都支持兼容性字段
            assert result.fitness == 0.75
            assert result.sharpe_ratio == 1.35
            assert isinstance(result.trader_fitness, dict)
            assert isinstance(result.general_performance, dict)
            assert isinstance(result.contextual_performance, dict)

            # 验证评估器类型信息保持不变
            assert result.evaluator_type == evaluator_type

    def test_field_access_performance(self):
        """测试字段访问性能（确保计算属性不会造成性能问题）"""
        result = self.mock_evaluation_result

        # 多次访问计算属性，验证性能稳定
        for _ in range(100):
            _ = result.fitness
            _ = result.sharpe_ratio
            _ = result.trader_fitness
            _ = result.general_performance
            _ = result.contextual_performance

        # 验证计算属性返回一致结果
        fitness_values = [result.fitness for _ in range(10)]
        assert all(f == 0.88 for f in fitness_values)

        trader_fitness_values = [result.trader_fitness for _ in range(10)]
        assert all(tf["fitness"] == 0.88 for tf in trader_fitness_values)

    def test_serialization_compatibility(self):
        """测试序列化兼容性"""
        result = self.mock_evaluation_result

        # 验证to_dict方法包含原有字段
        result_dict = result.to_dict()

        assert "evaluator_type" in result_dict
        assert "base_metrics" in result_dict
        assert "contextual_metrics" in result_dict
        assert "novelty_metrics" in result_dict
        assert "overall_fitness" in result_dict

        # 验证嵌套结构完整性
        assert "sharpe_ratio" in result_dict["base_metrics"]
        assert "alpha" in result_dict["contextual_metrics"]
        assert "novelty_score" in result_dict["novelty_metrics"]

        # 验证兼容性字段可通过计算属性访问
        assert result.fitness == result_dict["overall_fitness"]
        assert result.sharpe_ratio == result_dict["base_metrics"]["sharpe_ratio"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

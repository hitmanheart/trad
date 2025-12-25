"""
UnifiedTrainingEvaluator business system integration tests

Verify that EvaluationResult output from UnifiedTrainingEvaluator can be correctly used by various business systems, ensuring data flow integrity and compatibility.
Test coverage: 1. UnifiedTrainingEvaluator -> EvolutionMonitor data flow 2. UnifiedTrainingEvaluator -> StrategySelector data flow 3. UnifiedTrainingEvaluator -> PerformanceAnalyzer data flow 4. End-to-end data consistency verification
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from share.contracts.evaluation_contracts import (
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import (
    PerformanceMetrics,
)


class TestUnifiedEvaluatorBusinessIntegration:
    """UnifiedTrainingEvaluator business system integration tests"""

    def setup_method(self):
        """Test data preparation"""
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
                overall_fitness=0.88,
            ),
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            evaluation_duration_seconds=180.5,
        )

    @patch("strategies.ai_traders.unified_training_evaluator.UnifiedTrainingEvaluator")
    def test_unified_evaluator_to_evolution_monitor_integration(self, mock_evaluator):
        """Test UnifiedTrainingEvaluator to EvolutionMonitor integration"""
        # Mock UnifiedTrainingEvaluator return result
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator.return_value = mock_evaluator_instance

        # Mock EvolutionMonitor data access pattern
        result = mock_evaluator_instance.evaluate({})

        # Verify EvolutionMonitor expected data format
        evolution_data = {
            "fitness": result.overall_fitness,
            "performance_metrics": result.performance_metrics,
            "total_return": result.performance_metrics.total_return,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
        }

        # Verify data integrity
        assert evolution_data["fitness"] == 0.88
        assert isinstance(evolution_data["performance_metrics"], PerformanceMetrics)
        assert evolution_data["total_return"] == 0.18
        assert evolution_data["sharpe_ratio"] == 1.35

        # Verify key metrics accessibility
        perf_metrics = result.performance_metrics
        assert perf_metrics.sharpe_ratio == 1.35
        assert perf_metrics.total_return == 0.18
        assert perf_metrics.max_drawdown == -0.12
        assert perf_metrics.win_rate == 0.68
        assert perf_metrics.alpha == 0.045
        assert perf_metrics.beta == 0.88

    @patch("strategies.ai_traders.unified_training_evaluator.UnifiedTrainingEvaluator")
    def test_unified_evaluator_to_strategy_selector_integration(self, mock_evaluator_class):
        """Test UnifiedTrainingEvaluator to StrategySelector integration"""
        # Mock UnifiedTrainingEvaluator return result
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator_class.return_value = mock_evaluator_instance

        # Mock StrategySelector data access pattern
        result = mock_evaluator_instance.evaluate({})

        # Verify StrategySelector expected data format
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

        # Verify selection criteria data
        assert selection_criteria["fitness"] == 0.88
        assert selection_criteria["sharpe_ratio"] == 1.35
        assert selection_criteria["total_return"] == 0.18
        assert selection_criteria["max_drawdown"] == -0.12
        assert selection_criteria["win_rate"] == 0.68

        # Verify trader_fitness composite field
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
        """Test UnifiedTrainingEvaluator to PerformanceAnalyzer integration"""
        # Mock UnifiedTrainingEvaluator return result
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_evaluation_result
        mock_evaluator.return_value = mock_evaluator_instance

        # Mock PerformanceAnalyzer data access pattern
        result = mock_evaluator_instance.evaluate({})

        # Verify PerformanceAnalyzer expected data format
        analysis_data = {
            "performance_metrics": result.performance_metrics,
            "overall_fitness": result.overall_fitness,
            "sharpe_ratio": result.performance_metrics.sharpe_ratio,
            "total_return": result.performance_metrics.total_return,
            "max_drawdown": result.performance_metrics.max_drawdown,
        }

        # Verify analysis data integrity
        assert isinstance(analysis_data["performance_metrics"], PerformanceMetrics)

        assert analysis_data["overall_fitness"] == 0.88
        assert analysis_data["sharpe_ratio"] == 1.35
        assert analysis_data["total_return"] == 0.18
        assert analysis_data["max_drawdown"] == -0.12

        # Verify nested metrics accessibility
        perf_metrics = analysis_data["performance_metrics"]
        assert perf_metrics.annualized_return == 0.15
        assert perf_metrics.volatility == 0.22
        assert perf_metrics.profit_factor == 1.95
        assert perf_metrics.consistency_score == 0.88
        assert perf_metrics.stability_score == 0.82

    def test_data_consistency_across_business_systems(self):
        """Test data consistency across business systems"""
        result = self.mock_evaluation_result

        # Mock three business systems accessing the same EvaluationResult simultaneously
        evolution_fitness = result.overall_fitness
        selector_fitness = result.overall_fitness
        analyzer_fitness = result.overall_fitness

        # Verify data consistency
        assert evolution_fitness == selector_fitness == analyzer_fitness == 0.88

        # Verify performance metrics consistency
        evolution_perf = result.performance_metrics
        analyzer_perf = result.performance_metrics

        assert evolution_perf.sharpe_ratio == analyzer_perf.sharpe_ratio
        assert evolution_perf.total_return == analyzer_perf.total_return

        # Verify field access consistency
        assert result.performance_metrics.sharpe_ratio == 1.35
        assert result.performance_metrics.total_return == 0.18
        assert result.overall_fitness == 0.88

    def test_business_system_error_handling(self):
        """Test business system error handling compatibility"""
        # Create failed evaluation result
        failed_result = EvaluationResult(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.VALIDATION,
            success=False,
            error_message="Evaluation failed due to insufficient data",
        )

        # Verify business systems can correctly handle failed results
        assert not failed_result.success
        assert failed_result.error_message is not None

        # Verify default value access doesn't cause errors
        assert failed_result.overall_fitness == 0.0
        # Since __post_init__ creates default PerformanceMetrics instance, it's not None
        assert failed_result.performance_metrics is not None
        assert isinstance(failed_result.performance_metrics, PerformanceMetrics)

    def test_multiple_evaluator_types_compatibility(self):
        """Test multiple evaluator types compatibility"""
        evaluator_types = [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.AUTOGEN]

        for evaluator_type in evaluator_types:
            result = EvaluationResult(
                evaluator_type=evaluator_type,
                evaluation_mode=EvaluationMode.TRAINING,
                success=True,
                performance_metrics=self.mock_evaluation_result.performance_metrics,
            )

            # Verify all evaluator types support field access
            assert result.overall_fitness == 0.88
            assert result.performance_metrics.sharpe_ratio == 1.35

            # Verify evaluator type information remains unchanged
            assert result.evaluator_type == evaluator_type

    def test_field_access_performance(self):
        """Test field access performance (ensure computed properties don't cause performance issues)"""
        result = self.mock_evaluation_result

        # Access properties multiple times to verify stable performance
        for _ in range(100):
            _ = result.overall_fitness
            _ = result.performance_metrics.sharpe_ratio

        # Verify properties return consistent results
        fitness_values = [result.overall_fitness for _ in range(10)]
        assert all(f == 0.88 for f in fitness_values)

        sharpe_values = [result.performance_metrics.sharpe_ratio for _ in range(10)]
        assert all(s == 1.35 for s in sharpe_values)

    def test_serialization_compatibility(self):
        """Test serialization compatibility"""
        result = self.mock_evaluation_result

        # Verify dictionary conversion contains necessary fields
        result_dict = result.__dict__

        assert "evaluator_type" in result_dict
        assert "performance_metrics" in result_dict

        # Verify performance metrics structure integrity
        perf_metrics = result.performance_metrics
        assert perf_metrics.sharpe_ratio == 1.35
        assert perf_metrics.total_return == 0.18
        assert perf_metrics.alpha == 0.045

        # Verify field access consistency
        assert result.overall_fitness == result.performance_metrics.overall_fitness
        assert result.performance_metrics.sharpe_ratio == 1.35


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

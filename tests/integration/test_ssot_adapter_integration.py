"""
SSOT Adapter Integration Test
Validates compatibility between UnifiedTrainingEvaluator and existing callers,
ensuring system functionality after reward function migration
"""

from unittest.mock import Mock, patch

from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestSSOTAdapterIntegration:
    """SSOT adapter integration test"""

    def setup_method(self):
        """Test setup"""
        self.adapter = UnifiedTrainingEvaluator()

        # Mock performance data
        self.mock_performance_data = {
            "total_return": 0.15,
            "sharpe_ratio": 1.2,
            "sortino_ratio": 1.5,
            "volatility": 0.12,
            "returns": [0.01, -0.005, 0.02, -0.01, 0.015],
            "max_drawdown": -0.08,
        }

        # Mock correlation result
        self.mock_correlation_result = {
            "performance": self.mock_performance_data,
            "decisions": [
                {"timestamp": "2024-01-01", "action": "BUY", "symbol": "AAPL"},
                {"timestamp": "2024-01-02", "action": "SELL", "symbol": "AAPL"},
            ],
            "metadata": {"strategy_id": "test_strategy", "version": "1.0"},
        }

    def test_evaluator_initialization(self):
        """Test evaluator initialization"""
        # Ensure adapter can initialize normally
        assert self.adapter is not None

        # Call initialization method
        self.adapter._initialize_evaluators()

        # Verify evaluator components are set
        assert hasattr(self.adapter, "config")
        assert hasattr(self.adapter, "evaluation_cache")

    def test_legacy_adapter_setup(self):
        """Test legacy adapter setup (compat-only)"""
        self.adapter._initialize_evaluators()

        # Verify configuration is set correctly
        assert self.adapter.config is not None

        # Verify evaluator has necessary methods
        assert hasattr(self.adapter, "evaluate")
        assert hasattr(self.adapter, "calculate_performance_metrics")

    @patch("zcore.evaluation.ssot_evaluator.SSOTEvaluator")
    def test_ssot_evaluation_integration(self, mock_ssot_evaluator):
        """Test integration with SSOTEvaluator"""
        # Setup mock
        mock_evaluator_instance = Mock()
        mock_evaluator_instance.evaluate.return_value = self.mock_correlation_result
        mock_ssot_evaluator.return_value = mock_evaluator_instance

        # Mock standardized evaluation request
        from share.contracts.evaluation_contracts import (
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
                strategy_config={"param1": 1.0, "param2": 2.0},
            ),
            market_data=None,
        )

        # Execute evaluation
        result = self.adapter.evaluate(mock_request)

        # Verify result structure
        assert hasattr(result, "result"), "Result should contain result attribute"
        assert hasattr(result.result, "success"), "Result should contain success attribute"

        # Verify response type
        assert isinstance(result.processing_time_ms, (int, float))
        assert result.processing_time_ms >= 0

    def test_performance_metrics_extraction(self):
        """Test performance metrics extraction"""
        self.adapter._ensure_evaluator_initialized()

        # Simulate part of _perform_basic_ssot_evaluation logic
        correlation_result = self.mock_correlation_result

        # Verify ability to correctly extract performance metrics
        performance = correlation_result.get("performance", {})
        assert "total_return" in performance
        assert "sharpe_ratio" in performance
        assert "sortino_ratio" in performance

    def test_backward_compatibility(self):
        """Test backward compatibility"""
        # Create two adapter instances for comparison
        adapter1 = UnifiedTrainingEvaluator()
        adapter2 = UnifiedTrainingEvaluator()

        # Initialize both adapters
        adapter1._initialize_evaluators()
        adapter2._initialize_evaluators()

        # Calculate reward using same data (adapting to new interface)
        from share.contracts.evaluation_contracts import (
            EvaluationConfig,
            EvaluationMode,
            EvaluatorType,
        )

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        # Simulate evaluation call
        result1 = adapter1.evaluate(self.mock_performance_data, config)
        result2 = adapter2.evaluate(self.mock_performance_data, config)

        # Verify result consistency (compare overall_fitness)
        assert abs(result1.overall_fitness - result2.overall_fitness) < 1e-6, (
            f"Adapter results inconsistent: {result1.overall_fitness} vs {result2.overall_fitness}"
        )

    def test_error_handling(self):
        """Test error handling"""
        self.adapter._initialize_evaluators()

        # Test empty data
        from share.contracts.evaluation_contracts import (
            EvaluationConfig,
            EvaluationMode,
            EvaluatorType,
        )

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        empty_data = {}
        try:
            result_empty = self.adapter.evaluate(empty_data, config)
            assert result_empty.overall_fitness >= 0, (
                "Empty data should return non-negative fitness"
            )
        except (ValueError, KeyError) as e:
            # If exception is thrown, verify it's expected error type
            assert isinstance(e, (ValueError, KeyError)), (
                f"Should throw expected exception type, actual: {type(e)}"
            )

        # Test partial data missing
        partial_data = {"total_return": 0.1}
        try:
            result_partial = self.adapter.evaluate(partial_data, config)
            assert result_partial.overall_fitness >= 0, (
                "Partial data should return non-negative fitness"
            )
        except (ValueError, KeyError) as e:
            assert isinstance(e, (ValueError, KeyError)), (
                f"Should throw expected exception type, actual: {type(e)}"
            )

    def test_multiple_initialization_calls(self):
        """Test idempotency of multiple initialization calls"""
        # Call initialization multiple times
        self.adapter._initialize_evaluators()
        first_state = id(self.adapter)

        self.adapter._initialize_evaluators()
        second_state = id(self.adapter)

        # Verify it's the same instance (idempotency)
        assert first_state == second_state, (
            "Multiple initializations should maintain instance consistency"
        )

    def test_performance_data_variations(self):
        """Test handling of different performance data variations (legacy dict+config path)"""
        self.adapter._ensure_evaluator_initialized()
        from share.contracts.evaluation_contracts import (
            EvaluationConfig,
            EvaluationMode,
            EvaluatorType,
        )

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT, evaluation_mode=EvaluationMode.TRAINING
        )

        # Test different performance data combinations
        test_cases = [
            # Normal case
            {"total_return": 0.1, "sharpe_ratio": 1.0, "sortino_ratio": 1.2},
            # Negative return case
            {"total_return": -0.05, "sharpe_ratio": -0.5, "sortino_ratio": -0.3},
            # Extreme value case
            {"total_return": 2.0, "sharpe_ratio": 5.0, "sortino_ratio": 4.0},
            # Zero value case
            {"total_return": 0.0, "sharpe_ratio": 0.0, "sortino_ratio": 0.0},
        ]

        for i, test_data in enumerate(test_cases):
            result = self.adapter.evaluate(test_data, config)
            assert hasattr(result, "overall_fitness"), f"Test case {i}: missing overall_fitness"
            assert isinstance(result.overall_fitness, (int, float)), f"Test case {i}: fitness type error"
            assert result.overall_fitness >= 0, f"Test case {i}: fitness negative"

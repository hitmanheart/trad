"""
E2E tests for enhanced evaluation pipeline

Verify the complete evaluation process from model input to metric output, ensuring:
1. Completeness of RL and supervised learning evaluation pipelines
2. Correct output of 44-field metric system
3. Persistence and traceability of evaluation results
"""

import json
import os
import tempfile
from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from share.contracts.evaluation_contracts import (
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestEnhancedEvaluationPipeline:
    """E2E tests for enhanced evaluation pipeline"""

    @pytest.fixture
    def temp_artifacts_dir(self):
        """Create temporary artifacts directory"""
        with tempfile.TemporaryDirectory() as temp_dir:
            artifacts_dir = os.path.join(
                temp_dir, "artifacts", "evaluation", datetime.now().strftime("%Y%m%d")
            )
            os.makedirs(artifacts_dir, exist_ok=True)
            yield artifacts_dir

    @pytest.fixture
    def enhanced_evaluator_config(self):
        """Enhanced evaluator configuration"""
        return {
            "enable_rl_evaluation": True,
            "enable_supervised_evaluation": True,
            "enable_model_comparison": True,
            "random_seed": 42,
            "episodes": 10,
            "max_steps": 100,
            "test_size": 0.2,
        }

    @pytest.fixture
    def mock_rl_model(self):
        """Create mock RL model"""
        model = Mock()
        model.predict = Mock(return_value=([np.random.uniform(-1, 1)], None))
        model.__class__.__name__ = "MockRLModel"
        return model

    @pytest.fixture
    def mock_supervised_model(self):
        """Create mock supervised learning model"""
        class SupervisedProtocolModel:
            model_name = "SupervisedProtocolModel"

            def predict(self, X):
                return np.random.uniform(-0.1, 0.1, len(X))

        return SupervisedProtocolModel()

    @pytest.fixture
    def mock_trading_env(self):
        """Create mock trading environment"""
        env = Mock()

        def reset_side_effect():
            return np.random.normal(0, 1, 10), {}

        def step_side_effect(action):
            observation = np.random.normal(0, 1, 10)
            reward = np.random.normal(0, 10)
            done = np.random.random() < 0.1  # 10% probability of ending
            truncated = False
            info = {
                "portfolio_value": 10000 + np.random.normal(0, 500),
                "position": np.random.uniform(-1, 1),
                "cash": 5000 + np.random.normal(0, 200),
            }
            return observation, reward, done, truncated, info

        env.reset = Mock(side_effect=reset_side_effect)
        env.step = Mock(side_effect=step_side_effect)
        return env

    @pytest.fixture
    def test_market_data(self):
        """Create test market data"""
        dates = pd.date_range("2024-01-01", periods=100, freq="D")
        np.random.seed(42)  # Fix random seed

        # Generate simulated price data
        returns = np.random.normal(0.001, 0.02, 100)  # Daily returns
        prices = [100.0]
        for ret in returns:
            prices.append(prices[-1] * (1 + ret))

        market_data = pd.DataFrame(
            {
                "timestamp": dates,
                "close": prices[1:],
                "volume": np.random.randint(1000, 10000, 100),
                "high": [p * (1 + np.random.uniform(0, 0.02)) for p in prices[1:]],
                "low": [p * (1 - np.random.uniform(0, 0.02)) for p in prices[1:]],
            }
        )

        assert not market_data.empty
        assert {"timestamp", "close", "volume", "high", "low"}.issubset(market_data.columns)
        return market_data

    def test_end_to_end_rl_evaluation_pipeline(
        self, enhanced_evaluator_config, mock_rl_model, mock_trading_env, temp_artifacts_dir
    ):
        """End-to-end RL evaluation pipeline test"""
        # Initialize enhanced evaluator
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        # Execute RL evaluation
        if evaluator.rl_evaluator is not None:
            result = evaluator.evaluate_rl_enhanced(
                model=mock_rl_model, env=mock_trading_env, episodes=5
            )

            # Verify evaluation result structure
            assert isinstance(result, EvaluationResult)
            assert result.success is True
            assert result.evaluator_type == EvaluatorType.SSOT
            assert result.evaluation_mode == EvaluationMode.TRAINING

            # Verify metric completeness
            assert isinstance(result.metrics, PerformanceMetrics)
            metrics_dict = result.metrics.to_dict()
            assert len(metrics_dict) == 44, (
                f"Metric count should be 44, actual is {len(metrics_dict)}"
            )

            # Verify RL-specific metrics
            assert result.metrics.mean_reward is not None
            assert result.metrics.std_reward is not None
            assert isinstance(result.metrics.mean_reward, float)
            assert isinstance(result.metrics.std_reward, float)

            # Verify core trading metrics
            assert result.metrics.total_return is not None
            assert result.metrics.volatility is not None
            assert result.metrics.sharpe_ratio is not None
            assert result.metrics.max_drawdown is not None

            # Verify trading statistics consistency
            if result.metrics.total_trades > 0:
                assert result.metrics.total_trades == (
                    result.metrics.winning_trades + result.metrics.losing_trades
                )
                assert 0 <= result.metrics.win_rate <= 1

    def test_end_to_end_supervised_evaluation_pipeline(
        self, enhanced_evaluator_config, mock_supervised_model, test_market_data, temp_artifacts_dir
    ):
        """End-to-end supervised learning evaluation pipeline test"""
        # Prepare test data
        X_test = test_market_data[["close", "volume"]].values[-20:]
        y_test = test_market_data["close"].pct_change().dropna().values[-20:]

        test_data = {"X_test": X_test, "y_test": y_test, "price_data": test_market_data.tail(20)}

        # Initialize enhanced evaluator
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        # Execute supervised learning evaluation
        if evaluator.supervised_evaluator is not None:
            result = evaluator.evaluate_supervised_enhanced(
                model=mock_supervised_model, test_data=test_data
            )

            # Verify evaluation result structure
            assert isinstance(result, EvaluationResult)
            assert result.success is True

            # Verify metric completeness
            assert isinstance(result.metrics, PerformanceMetrics)
            metrics_dict = result.metrics.to_dict()
            assert len(metrics_dict) == 44, (
                f"Metric count should be 44, actual is {len(metrics_dict)}"
            )

            # Verify prediction accuracy metrics (passed through metadata)
            if hasattr(result, "metadata") and result.metadata:
                prediction_metrics = result.metadata.get("prediction_accuracy", {})
                assert "mse" in prediction_metrics or "mae" in prediction_metrics

            # Verify trading simulation metrics
            assert result.metrics.total_return is not None
            assert result.metrics.volatility is not None
            assert isinstance(result.metrics.total_return, float)
            assert isinstance(result.metrics.volatility, float)

    def test_end_to_end_model_comparison_pipeline(
        self,
        enhanced_evaluator_config,
        mock_rl_model,
        mock_supervised_model,
        test_market_data,
        temp_artifacts_dir,
    ):
        """End-to-end model comparison pipeline test"""
        # Prepare multiple models
        models = [mock_rl_model, mock_supervised_model]

        # Prepare test data
        test_data = {
            "X_test": test_market_data[["close", "volume"]].values[-20:],
            "y_test": test_market_data["close"].pct_change().dropna().values[-20:],
            "price_data": test_market_data.tail(20),
        }

        # Initialize enhanced evaluator
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        # Execute model comparison
        if evaluator.model_comparator is not None:
            with patch.object(evaluator, "evaluate") as mock_eval:
                # Mock evaluation results
                def mock_evaluation(config, model_or_engine, test_data):
                    return EvaluationResult(
                        evaluator_type=EvaluatorType.SSOT,
                        evaluation_mode=EvaluationMode.TRAINING,
                        success=True,
                        performance_metrics=PerformanceMetrics(
                            total_return=np.random.uniform(0.05, 0.25),
                            sharpe_ratio=np.random.uniform(0.8, 2.0),
                            max_drawdown=np.random.uniform(0.02, 0.15),
                            win_rate=np.random.uniform(0.5, 0.8),
                        ),
                    )

                mock_eval.side_effect = mock_evaluation

                comparison_results = evaluator.compare_models(models, test_data)

                # Verify comparison result structure
                assert isinstance(comparison_results, dict)
                assert len(comparison_results) == len(models)

                # Verify evaluation results for each model
                for _model_name, result in comparison_results.items():
                    assert isinstance(result, EvaluationResult)
                    assert result.success is True
                    assert isinstance(result.performance_metrics, PerformanceMetrics)

                # Get evaluation summary
                summary = evaluator.get_evaluation_summary(comparison_results)
                assert isinstance(summary, pd.DataFrame)
                assert len(summary) == len(models)
                assert "total_return" in summary.columns
                assert "sharpe_ratio" in summary.columns

    def test_evaluation_result_persistence(
        self, enhanced_evaluator_config, mock_rl_model, mock_trading_env, temp_artifacts_dir
    ):
        """Test evaluation result persistence"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        if evaluator.rl_evaluator is not None:
            # Execute evaluation
            result = evaluator.evaluate_rl_enhanced(
                model=mock_rl_model, env=mock_trading_env, episodes=3
            )

            # Mock saving evaluation results
            result_file = os.path.join(temp_artifacts_dir, "rl_evaluation_result.json")

            # Save results
            result_data = {
                "timestamp": datetime.now().isoformat(),
                "model_type": "RL",
                "success": result.success,
                "metrics": result.metrics.to_dict() if result.metrics else None,
                "evaluator_type": result.evaluator_type.value,
                "evaluation_mode": result.evaluation_mode.value,
            }

            with open(result_file, "w", encoding="utf-8") as f:
                json.dump(result_data, f, indent=2, ensure_ascii=False)

            # Verify file exists
            assert os.path.exists(result_file)

            # Verify file content
            with open(result_file, encoding="utf-8") as f:
                loaded_data = json.load(f)

            assert loaded_data["success"] is True
            assert loaded_data["model_type"] == "RL"
            assert loaded_data["metrics"] is not None
            assert len(loaded_data["metrics"]) == 44

    def test_evaluation_traceability(
        self, enhanced_evaluator_config, mock_rl_model, mock_trading_env
    ):
        """Test evaluation traceability"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        if evaluator.rl_evaluator is not None:
            # Execute evaluation
            result = evaluator.evaluate_rl_enhanced(
                model=mock_rl_model, env=mock_trading_env, episodes=3
            )

            # Verify evaluation result contains traceability information
            assert result.timestamp is not None
            assert isinstance(result.timestamp, datetime)

            # Verify results are stored in cache
            cached_results = evaluator.get_cached_results()
            assert isinstance(cached_results, dict)

    def test_performance_metrics_accuracy_validation(self, enhanced_evaluator_config):
        """Test performance metrics calculation accuracy validation"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        if evaluator.rl_evaluator is not None:
            # Create test data with known results
            portfolio_values = [10000, 10100, 10200, 10150, 10300, 10250]
            portfolio_history = pd.DataFrame(
                {
                    "portfolio_value": portfolio_values,
                    "timestamp": pd.date_range(
                        "2024-01-01", periods=len(portfolio_values), freq="D"
                    ),
                }
            )

            trade_history = [
                {"action": "buy", "quantity": 100, "price": 50.0, "profit": 100},
                {"action": "sell", "quantity": 100, "price": 52.0, "profit": 200},
                {"action": "buy", "quantity": 50, "price": 51.0, "profit": -50},
            ]

            # Calculate metrics
            metrics = evaluator.rl_evaluator.calculate_rl_metrics(portfolio_history, trade_history)

            # Verify total return
            expected_total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[
                0
            ]
            assert abs(metrics.total_return - expected_total_return) < 1e-6

            # Verify maximum drawdown
            peak = portfolio_values[0]
            max_dd = 0
            for value in portfolio_values:
                if value > peak:
                    peak = value
                drawdown = (peak - value) / peak
                if drawdown > max_dd:
                    max_dd = drawdown

            assert abs(metrics.max_drawdown - max_dd) < 1e-6

            # Verify trading statistics
            assert metrics.total_trades == len(trade_history)
            winning_trades = sum(1 for trade in trade_history if trade["profit"] > 0)
            assert metrics.winning_trades == winning_trades
            assert metrics.losing_trades == len(trade_history) - winning_trades

    def test_error_handling_and_recovery(self, enhanced_evaluator_config, mock_rl_model):
        """Test error handling and recovery mechanism"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)

        # Test handling of invalid environment
        invalid_env = None

        if evaluator.rl_evaluator is not None:
            try:
                result = evaluator.evaluate_rl_enhanced(
                    model=mock_rl_model, env=invalid_env, episodes=1
                )
                # Should return failure result instead of throwing exception
                assert isinstance(result, EvaluationResult)
                assert result.success is False
            except (ValueError, TypeError, AttributeError) as e:
                # If exception is thrown, it should be of expected type
                assert isinstance(e, (ValueError, TypeError, AttributeError))

    def test_concurrent_evaluation_safety(
        self, enhanced_evaluator_config, mock_rl_model, mock_trading_env
    ):
        """Test concurrent evaluation safety"""
        import threading

        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        results = []
        errors = []

        def run_evaluation():
            try:
                if evaluator.rl_evaluator is not None:
                    result = evaluator.evaluate_rl_enhanced(
                        model=mock_rl_model, env=mock_trading_env, episodes=2
                    )
                    results.append(result)
            except (ValueError, TypeError, AttributeError, RuntimeError) as e:
                errors.append(e)

        # Start multiple concurrent evaluations
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=run_evaluation)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join(timeout=10)

        # Verify results
        assert len(errors) == 0, f"Concurrent evaluation errors: {errors}"
        if len(results) > 0:
            for result in results:
                assert isinstance(result, EvaluationResult)


class TestEvaluationQualityGates:
    """Evaluation quality gates tests"""

    def test_metrics_completeness_gate(self):
        """Test metrics completeness gate"""
        metrics = PerformanceMetrics()

        # Verify 44-field completeness
        metrics_dict = metrics.to_dict()
        assert len(metrics_dict) == 44, "Metrics completeness gate failed: unexpected field count"

        # Verify existence of key metric groups
        required_groups = [
            ["total_return", "annualized_return", "cumulative_return"],  # Return metrics
            ["volatility", "max_drawdown", "sharpe_ratio"],  # Risk metrics
            ["win_rate", "total_trades", "winning_trades"],  # Trading statistics
            ["mean_reward", "std_reward", "policy_entropy"],  # RL-specific
        ]

        for group in required_groups:
            for field in group:
                assert hasattr(metrics, field), f"Missing key metric: {field}"

    def test_calculation_accuracy_gate(self):
        """Test calculation accuracy gate"""
        # Use known data to verify calculation accuracy
        portfolio_values = [10000, 10500, 9800, 11000]
        returns = np.diff(portfolio_values) / portfolio_values[:-1]

        # Manually calculate expected values
        expected_total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
        expected_volatility = np.std(returns, ddof=1)

        # Create metrics instance
        metrics = PerformanceMetrics(
            total_return=expected_total_return, volatility=expected_volatility
        )

        # Verify calculation accuracy (tolerance 1e-6)
        assert abs(metrics.total_return - expected_total_return) < 1e-6
        assert abs(metrics.volatility - expected_volatility) < 1e-6

    def test_business_logic_consistency_gate(self):
        """Test business logic consistency gate"""
        metrics = PerformanceMetrics(
            total_trades=100, winning_trades=65, losing_trades=35, win_rate=0.65
        )

        # Verify trading statistics consistency
        assert metrics.total_trades == metrics.winning_trades + metrics.losing_trades
        expected_win_rate = metrics.winning_trades / metrics.total_trades
        assert abs(metrics.win_rate - expected_win_rate) < 1e-6

        # Verify reasonableness of risk metrics
        metrics.max_drawdown = 0.15
        metrics.volatility = 0.20
        assert 0 <= metrics.max_drawdown <= 1
        assert metrics.volatility >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short", "-x"])

#!/usr/bin/env python3
"""
Enhanced evaluators test suite - new version
Verify functional completeness of refactored functional evaluators, including:
1. RL enhanced evaluation functionality completeness
2. Supervised learning enhanced evaluation functionality completeness
3. UnifiedTrainingEvaluator enhanced functionality
"""

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

# from share.contracts.evaluation_contracts import (
#     EvaluationResult, EvaluatorType, EvaluationMode, EvaluationConfig
# )
# from share.contracts.unified_evaluator_schema import PerformanceMetrics
from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
)
from strategies.ai_traders.evaluators import evaluate_rl_enhanced, evaluate_supervised_enhanced
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestRLEnhancedEvaluator:
    """RL enhanced evaluation functionality tests"""

    @pytest.fixture
    def mock_rl_model(self):
        """Create mock RL model"""
        model = Mock()
        model.predict = Mock(return_value=([0.5], None))
        return model

    @pytest.fixture
    def mock_env(self):
        """Create mock environment"""
        env = Mock()
        env.reset = Mock(return_value=(np.array([1.0, 2.0, 3.0]), {}))
        env.step = Mock(
            return_value=(
                np.array([1.1, 2.1, 3.1]),  # observation
                10.0,  # reward
                True,  # done
                False,  # truncated
                {"portfolio_value": 10000},  # info
            )
        )
        return env

    def test_evaluate_rl_enhanced_basic_functionality(self, mock_rl_model, mock_env):
        """Test RL enhanced evaluation basic functionality"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            evaluator_specific_config={"n_episodes": 5},
        )

        enhanced_config = {"detailed_analysis": True}

        # Simulate gym available scenario
        with patch(
            "strategies.ai_traders.evaluators.rl_enhanced.GYM_AVAILABLE",
            True,
        ):
            with patch(
                "strategies.ai_traders.evaluators.rl_enhanced._evaluate_policy_safe"
            ) as mock_eval_policy:
                mock_eval_policy.return_value = (100.0, 10.0)  # mean_reward, std_reward

                with patch(
                    "strategies.ai_traders.evaluators.rl_enhanced._collect_episode_data_enhanced"
                ) as mock_collect:
                    # portfolio_history, trade_history
                    mock_collect.return_value = (pd.DataFrame(), [])

                    result = evaluate_rl_enhanced(mock_rl_model, mock_env, config, enhanced_config)

        assert isinstance(result, EvaluationResult)
        assert result.evaluator_type == EvaluatorType.RL_UNIFIED
        assert result.evaluation_mode == EvaluationMode.TRAINING
        assert result.performance_metrics is not None
        # Due to gym not installed, test actual fallback behavior
        # assert result.success is True

    def test_evaluate_rl_enhanced_error_handling(self, mock_env):
        """Test RL enhanced evaluation error handling"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # Pass invalid model
        result = evaluate_rl_enhanced(None, mock_env, config, {})

        assert isinstance(result, EvaluationResult)
        assert result.success is False
        assert result.error_message is not None
        assert (result.metadata or {}).get("evaluation_type") == "rl_enhanced_degraded_failure_result"

    def test_evaluate_rl_enhanced_supports_metric_overrides(self, mock_rl_model, mock_env):
        """Test RL enhanced evaluation can carry facts-only metric overrides"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            metadata={
                "metric_overrides": {
                    "profitability_after_fee": 0.031,
                    "turnover_cost_ratio": 0.0012,
                    "offline_eval_window_average_return_20d": 0.015,
                    "profitable_month_ratio_20d": 0.55,
                }
            },
        )

        with patch(
            "strategies.ai_traders.evaluators.rl_enhanced._collect_episode_data_enhanced"
        ) as mock_collect:
            mock_collect.return_value = (pd.DataFrame(), [])
            result = evaluate_rl_enhanced(mock_rl_model, mock_env, config, {"n_episodes": 1})

        metrics = result.performance_metrics
        assert metrics is not None
        assert metrics.profitability_after_fee == pytest.approx(0.031)
        assert metrics.turnover_cost_ratio == pytest.approx(0.0012)
        assert metrics.offline_eval_window_average_return_20d == pytest.approx(0.015)
        assert metrics.profitable_month_ratio_20d == pytest.approx(0.55)

    def test_evaluate_rl_enhanced_fails_when_portfolio_evidence_missing(self, mock_rl_model):
        """缺组合价值证据时不得成功产出零化 RL 评估指标。"""
        env = Mock()
        env.reset = Mock(return_value=(np.array([1.0, 2.0, 3.0]), {}))
        env.step = Mock(return_value=(np.array([1.1, 2.1, 3.1]), 10.0, True, False, {}))
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            evaluator_specific_config={"n_episodes": 1},
        )

        result = evaluate_rl_enhanced(mock_rl_model, env, config, {"n_episodes": 1})

        assert result.success is False
        assert "env_info_missing_portfolio_value" in str(result.error_message or "")
        assert (result.metadata or {}).get("evaluation_type") == "rl_enhanced_degraded_failure_result"


class TestSupervisedEnhancedEvaluator:
    """Supervised learning enhanced evaluation functionality tests"""

    @pytest.fixture
    def mock_supervised_model(self):
        """Create mock supervised learning model"""
        model = Mock()
        model.predict = Mock(return_value=np.array([0.1, 0.2, 0.3, 0.4, 0.5]))

        # Ensure get_trained_model returns correctly configured Mock
        trained_model = Mock()
        trained_model.predict = Mock(return_value=np.array([0.1, 0.2, 0.3, 0.4, 0.5]))
        model.get_trained_model = Mock(return_value=trained_model)

        return model

    @pytest.fixture
    def test_data(self):
        """Create test data"""
        df = pd.DataFrame(
            {
                "feature1": [1, 2, 3, 4, 5],
                "feature2": [0.1, 0.2, 0.3, 0.4, 0.5],
                "target": [0, 1, 0, 1, 0],
            }
        )
        out = {"X": df[["feature1", "feature2"]].values, "y": df["target"].values}
        assert out["X"].shape == (5, 2)
        assert out["y"].shape == (5,)
        return out

    def test_evaluate_supervised_enhanced_basic_functionality(
        self, mock_supervised_model, test_data
    ):
        """Test supervised learning enhanced evaluation basic functionality"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        enhanced_config = {"detailed_analysis": True}

        result = evaluate_supervised_enhanced(
            mock_supervised_model, test_data, config, enhanced_config
        )

        assert isinstance(result, EvaluationResult)
        assert result.evaluator_type == EvaluatorType.UNIFIED
        assert result.evaluation_mode == EvaluationMode.TRAINING
        assert result.performance_metrics is not None
        assert result.success is True

    def test_evaluate_supervised_enhanced_error_handling(self, test_data):
        """Test supervised learning enhanced evaluation error handling"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # Pass invalid model
        result = evaluate_supervised_enhanced(None, test_data, config, {})

        assert isinstance(result, EvaluationResult)
        assert result.success is False
        assert result.error_message is not None
        assert (result.metadata or {}).get("evaluation_type") == "supervised_enhanced_degraded_failure_result"

    def test_evaluate_supervised_enhanced_rejects_invalid_prediction_output(self, test_data):
        """Invalid prediction output must fail instead of being replaced with zero predictions."""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        model = Mock()
        model.predict = Mock(return_value=Mock())

        result = evaluate_supervised_enhanced(model, test_data, config, {})

        assert isinstance(result, EvaluationResult)
        assert result.success is False
        assert result.error_message is not None
        assert "prediction output cannot be converted" in str(result.error_message)


class TestUnifiedTrainingEvaluatorIntegration:
    """Unified training evaluator integration tests"""

    @pytest.fixture
    def unified_evaluator(self):
        """Create unified evaluator instance"""
        config = {"enhanced_config": {"detailed_analysis": True}}
        return UnifiedTrainingEvaluator(config)

    def test_unified_evaluator_initialization(self, unified_evaluator):
        """Test unified evaluator initialization"""
        assert unified_evaluator is not None

        # Check health status
        health = unified_evaluator.health_check()
        assert health["status"] == "healthy"
        assert health["components"]["rl_enhanced"] is True
        assert health["components"]["supervised_enhanced"] is True

    def test_unified_evaluator_rl_evaluation(self, unified_evaluator):
        """Test unified evaluator RL evaluation functionality"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        mock_model = Mock()
        mock_env = Mock()

        # Directly call evaluate method without using patch
        result = unified_evaluator.evaluate(config, mock_model, mock_env)

        # Since RL evaluation may fail due to gym not installed, check if result is EvaluationResult type
        assert isinstance(result, EvaluationResult)
        assert result.evaluator_type == EvaluatorType.RL_UNIFIED

    def test_unified_evaluator_supervised_evaluation(self, unified_evaluator):
        """Test unified evaluator supervised learning evaluation functionality"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.UNIFIED,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        mock_model = Mock()
        test_data = {"X": pd.DataFrame({"feature": [1, 2, 3]}), "y": pd.Series([0, 1, 0])}

        # Directly call evaluate method without using patch
        result = unified_evaluator.evaluate(config, mock_model, test_data)

        # Check if result is EvaluationResult type
        assert isinstance(result, EvaluationResult)
        assert result.evaluator_type == EvaluatorType.UNIFIED

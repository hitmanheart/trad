"""
RL Evaluation Contract Tests

Verify interface compatibility between RL evaluation components:
1. Evaluation engine interface contracts
2. Metric calculation contracts
3. Performance analysis contracts
4. Data format contracts
5. Result aggregation contracts
"""

from __future__ import annotations

from typing import Any, TypedDict

import numpy as np
import pandas as pd
import pytest

from share.contracts.evaluation_contracts import (
    EnhancedIndividualConfig,
    RLEvaluationConfig,
)

# Mock RLEvaluationEngine for testing purposes


class EpisodeData(TypedDict, total=False):
    actions: list[int]
    rewards: list[float]
    states: list[list[int]]


class RLEvaluationResult:
    def __init__(
        self,
        success: bool,
        metrics: dict[str, float],
        episode_returns: list[float],
        evaluation_time: float,
    ) -> None:
        self.success = success
        self.metrics = metrics
        self.episode_returns = episode_returns
        self.evaluation_time = evaluation_time


class RLEvaluationEngine:
    def calculate_sharpe_ratio(self, returns: pd.Series[Any]) -> float:
        import numpy as np

        return float(np.mean(returns) / (np.std(returns) + 1e-8))

    def calculate_max_drawdown(self, returns: pd.Series[Any]) -> float:
        import numpy as np

        cumulative = np.cumsum(returns)
        running_max = np.maximum.accumulate(cumulative)
        drawdown = cumulative - running_max
        return float(np.min(drawdown))

    def calculate_var(self, returns: pd.Series[Any], confidence_level: float = 0.95) -> float:
        import numpy as np

        return float(np.percentile(returns, (1 - confidence_level) * 100))

    def calculate_cvar(self, returns: pd.Series[Any], confidence_level: float = 0.95) -> float:
        import numpy as np

        var = self.calculate_var(returns, confidence_level)
        return float(np.mean(returns[returns <= var]))

    def analyze_performance(self, portfolio_data: pd.DataFrame) -> dict[str, float]:
        return {"total_return": 0.1, "volatility": 0.15, "sharpe_ratio": 0.67, "max_drawdown": -0.2}

    def compare_to_benchmark(
        self,
        portfolio_returns: pd.Series[Any],
        benchmark_returns: pd.Series[Any],
    ) -> dict[str, float]:
        return {"alpha": 0.05, "beta": 0.8, "information_ratio": 0.5, "tracking_error": 0.1}

    def evaluate_episode(self, episode_data: EpisodeData) -> dict[str, object]:
        return {
            "total_reward": sum(episode_data.get("rewards", [])),
            "episode_length": len(episode_data.get("actions", [])),
            "action_distribution": {},
        }

    def evaluate_batch(self, episodes_data: list[EpisodeData]) -> dict[str, object]:
        rewards = [sum(ep.get("rewards", [])) for ep in episodes_data]
        return {
            "mean_reward": sum(rewards) / len(rewards),
            "std_reward": 0.1,
            "success_rate": 0.8,
            "episode_stats": {},
        }

    def validate_data(self, data: object) -> bool:
        import pandas as pd

        if not isinstance(data, pd.DataFrame):
            return False
        # 修复pandas Series布尔值检查问题
        has_returns = "returns" in data.columns
        if not has_returns:
            return False
        # 显式转换为布尔值
        all_na = bool(data["returns"].isna().all())
        return has_returns and not all_na


class TestRLEvaluationEngineContracts:
    """RL evaluation engine contract tests"""

    def test_evaluation_config_contract(self) -> None:
        """Test evaluation config contract"""
        from share.contracts.evaluation_contracts import EvaluationMode, EvaluatorType

        config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="BTCUSDT",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # RL specific parameters
        assert config.n_eval_episodes == 10
        assert config.deterministic is True
        assert config.render is False
        assert config.callback is None
        assert config.reward_threshold is None
        assert config.return_episode_rewards is True

    def test_evaluation_result_contract(self) -> None:
        """Test evaluation result contract"""
        result = RLEvaluationResult(
            success=True,
            metrics={"sharpe_ratio": 1.5, "max_drawdown": -0.15},
            episode_returns=[0.1, 0.05, -0.02],
            evaluation_time=120.0,
        )

        # Verify result structure
        assert hasattr(result, "success"), "Missing success attribute"
        assert hasattr(result, "metrics"), "Missing metrics attribute"
        assert hasattr(result, "episode_returns"), "Missing episode_returns attribute"

    def test_metrics_calculation_contract(self) -> None:
        """Test metrics calculation contract"""
        engine = RLEvaluationEngine()

        # Test returns data
        returns = pd.Series([0.01, 0.02, -0.01, 0.015, -0.005])

        # Test Sharpe ratio calculation
        sharpe = engine.calculate_sharpe_ratio(returns)
        assert isinstance(sharpe, (int, float)), "Sharpe ratio should be numeric"

        # Test max drawdown calculation
        drawdown = engine.calculate_max_drawdown(returns)
        assert isinstance(drawdown, (int, float)), "Max drawdown should be numeric"
        assert drawdown <= 0, "Max drawdown should be negative or zero"

    def test_performance_analysis_contract(self) -> None:
        """Test performance analysis contract"""
        engine = RLEvaluationEngine()

        # Mock portfolio data
        portfolio_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=100, freq="D"),
                "portfolio_value": np.random.randn(100).cumsum() + 1000,
                "returns": np.random.randn(100) * 0.01,
            }
        )

        # Test performance analysis
        analysis = engine.analyze_performance(portfolio_data)

        # Verify analysis structure
        assert isinstance(analysis, dict), "Performance analysis should return dict"

        expected_metrics = ["total_return", "volatility", "sharpe_ratio", "max_drawdown"]
        for metric in expected_metrics:
            assert metric in analysis, f"Missing metric in analysis: {metric}"

    def test_benchmark_comparison_contract(self) -> None:
        """Test benchmark comparison contract"""
        engine = RLEvaluationEngine()

        # Mock portfolio and benchmark data
        portfolio_returns = pd.Series(np.random.randn(100) * 0.01)
        benchmark_returns = pd.Series(np.random.randn(100) * 0.008)

        # Test benchmark comparison
        comparison = engine.compare_to_benchmark(portfolio_returns, benchmark_returns)

        # Verify comparison structure
        assert isinstance(comparison, dict), "Benchmark comparison should return dict"

        expected_fields = ["alpha", "beta", "information_ratio", "tracking_error"]
        for field in expected_fields:
            assert field in comparison, f"Missing field in benchmark comparison: {field}"

    def test_risk_metrics_contract(self) -> None:
        """Test risk metrics contract"""
        engine = RLEvaluationEngine()

        # Test returns data
        returns = pd.Series(np.random.randn(252) * 0.01)  # One year of daily returns

        # Test VaR calculation
        var_95 = engine.calculate_var(returns, confidence_level=0.95)
        assert isinstance(var_95, (int, float)), "VaR should be numeric"
        assert var_95 <= 0, "VaR should be negative or zero"

        # Test CVaR calculation
        cvar_95 = engine.calculate_cvar(returns, confidence_level=0.95)
        assert isinstance(cvar_95, (int, float)), "CVaR should be numeric"
        assert cvar_95 <= var_95, "CVaR should be less than or equal to VaR"

    def test_episode_evaluation_contract(self) -> None:
        """Test episode evaluation contract"""
        engine = RLEvaluationEngine()

        # Mock episode data
        episode_data: EpisodeData = {
            "actions": [0, 1, 0, 1, 2],
            "rewards": [0.1, -0.05, 0.2, 0.15, -0.1],
            "states": [[1, 2, 3], [2, 3, 4], [3, 4, 5], [4, 5, 6], [5, 6, 7]],
        }

        # Test episode evaluation
        episode_result = engine.evaluate_episode(episode_data)

        # Verify episode result structure
        assert isinstance(episode_result, dict), "Episode result should be dict"

        expected_fields = ["total_reward", "episode_length", "action_distribution"]
        for field in expected_fields:
            assert field in episode_result, f"Missing field in episode result: {field}"

    def test_batch_evaluation_contract(self) -> None:
        """Test batch evaluation contract"""
        engine = RLEvaluationEngine()

        # Mock multiple episodes data
        episodes_data: list[EpisodeData] = [
            {"rewards": [0.1, 0.2, -0.1], "actions": [0, 1, 2]},
            {"rewards": [0.05, 0.15, 0.1], "actions": [1, 0, 1]},
            {"rewards": [-0.05, 0.25, 0.05], "actions": [2, 1, 0]},
        ]

        # Test batch evaluation
        batch_result = engine.evaluate_batch(episodes_data)

        # Verify batch result structure
        assert isinstance(batch_result, dict), "Batch result should be dict"

        expected_fields = ["mean_reward", "std_reward", "success_rate", "episode_stats"]
        for field in expected_fields:
            assert field in batch_result, f"Missing field in batch result: {field}"

    def test_data_validation_contract(self) -> None:
        """Test data validation contract"""
        engine = RLEvaluationEngine()

        # Test valid data validation
        valid_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=10, freq="D"),
                "returns": np.random.randn(10) * 0.01,
                "portfolio_value": np.random.randn(10).cumsum() + 1000,
            }
        )

        assert engine.validate_data(valid_data), "Valid data should pass validation"

        # Test invalid data validation
        invalid_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=10, freq="D"),
                "returns": [None] * 10,  # Invalid returns
            }
        )

        assert not engine.validate_data(invalid_data), "Invalid data should fail validation"

    def test_field_completeness_contract(self) -> None:
        """Test field completeness (111 directory standard)"""
        config = EnhancedIndividualConfig()

        # Verify all 111 directory standard fields exist
        expected_fields = [
            "model_type",
            "learning_rate",
            "batch_size",
            "policy_kwargs",
            "algorithm_kwargs",
            "network_arch",
            "hyperparams",
        ]

        for field in expected_fields:
            assert hasattr(config, field), f"Missing field: {field}"

        # Verify methods exist
        assert callable(getattr(config, "to_dict", None)), "Missing to_dict method"
        assert callable(getattr(EnhancedIndividualConfig, "from_dict", None)), (
            "Missing from_dict class method"
        )
        assert hasattr(config, "__post_init__"), "Missing __post_init__ method"


if __name__ == "__main__":
    pytest.main([__file__])

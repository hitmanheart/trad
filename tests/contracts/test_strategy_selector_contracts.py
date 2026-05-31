"""
Strategy Selector Contract Tests

Verify interface compatibility between strategy selector components:
1. Strategy selection interface contracts
2. Performance evaluation contracts
3. Risk assessment contracts
4. Portfolio allocation contracts
5. Dynamic rebalancing contracts
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from strategies.strategy_evaluator_selector import StrategySelector


# Mock classes for testing
class StrategyConfig:
    """Mock strategy config for testing"""

    def __init__(
        self,
        strategy_type: str,
        risk_tolerance: float,
        allocation_method: str,
        rebalance_frequency: str,
    ) -> None:
        self.strategy_type = strategy_type
        self.risk_tolerance = risk_tolerance
        self.allocation_method = allocation_method
        self.rebalance_frequency = rebalance_frequency


class SelectionResult:
    """Mock selection result for testing"""

    def __init__(
        self,
        selected_strategies: list[str],
        allocation_weights: list[float],
        confidence_scores: list[float],
        selection_time: float,
    ) -> None:
        self.selected_strategies = selected_strategies
        self.allocation_weights = allocation_weights
        self.confidence_scores = confidence_scores
        self.selection_time = selection_time


class TestStrategySelectorContracts:
    """Strategy selector contract tests"""

    def test_strategy_config_contract(self) -> None:
        """Test strategy config contract"""
        config = StrategyConfig(
            strategy_type="momentum",
            risk_tolerance=0.15,
            allocation_method="equal_weight",
            rebalance_frequency="monthly",
        )

        # Verify required attributes exist
        required_attrs = [
            "strategy_type",
            "risk_tolerance",
            "allocation_method",
            "rebalance_frequency",
        ]
        for attr in required_attrs:
            assert hasattr(config, attr), f"StrategyConfig missing required attribute: {attr}"

    def test_selection_result_contract(self) -> None:
        """Test selection result contract"""
        result = SelectionResult(
            selected_strategies=["momentum", "mean_reversion"],
            allocation_weights=[0.6, 0.4],
            confidence_scores=[0.85, 0.75],
            selection_time=120.0,
        )

        # Verify result structure
        assert hasattr(result, "selected_strategies"), "Missing selected_strategies attribute"
        assert hasattr(result, "allocation_weights"), "Missing allocation_weights attribute"
        assert hasattr(result, "confidence_scores"), "Missing confidence_scores attribute"

    def test_performance_evaluation_contract(self) -> None:
        """Test performance evaluation contract"""
        selector = StrategySelector()

        # Mock strategy performance data
        performance_data = pd.DataFrame(
            {
                "strategy": ["momentum", "mean_reversion", "trend_following"],
                "returns": [0.12, 0.08, 0.15],
                "volatility": [0.18, 0.12, 0.22],
                "sharpe_ratio": [0.67, 0.67, 0.68],
                "max_drawdown": [-0.15, -0.08, -0.18],
            }
        )

        # Test performance evaluation
        evaluation = selector.evaluate_performance(performance_data)

        # Verify evaluation structure
        assert isinstance(evaluation, dict), "Performance evaluation should return dict"

        expected_metrics = ["risk_adjusted_return", "consistency_score", "drawdown_recovery"]
        for metric in expected_metrics:
            assert metric in evaluation, f"Missing metric in evaluation: {metric}"

    def test_risk_assessment_contract(self) -> None:
        """Test risk assessment contract"""
        selector = StrategySelector()

        # Mock portfolio data
        portfolio_returns: pd.Series[Any] = pd.Series(
            np.random.randn(252) * 0.01
        )  # One year of daily returns

        # Test risk assessment
        risk_assessment = selector.assess_risk(portfolio_returns)

        # Verify risk assessment structure
        assert isinstance(risk_assessment, dict), "Risk assessment should return dict"

        expected_fields = ["var_95", "cvar_95", "volatility", "beta", "correlation_risk"]
        for field in expected_fields:
            assert field in risk_assessment, f"Missing field in risk assessment: {field}"

    def test_allocation_optimization_contract(self) -> None:
        """Test allocation optimization contract"""
        selector = StrategySelector()

        # Mock strategy returns matrix
        returns_matrix = pd.DataFrame(
            {
                "momentum": np.random.randn(100) * 0.01,
                "mean_reversion": np.random.randn(100) * 0.008,
                "trend_following": np.random.randn(100) * 0.012,
            }
        )

        # Test allocation optimization
        optimal_weights = selector.optimize_allocation(returns_matrix)

        # Verify optimization result
        assert isinstance(optimal_weights, (dict, pd.Series)), (
            "Optimal weights should be dict or Series"
        )

        # Verify weights sum to 1
        if isinstance(optimal_weights, dict):
            total_weight = sum(optimal_weights.values())
        else:
            total_weight = optimal_weights.sum()

        assert abs(total_weight - 1.0) < 1e-6, "Allocation weights should sum to 1"

    def test_dynamic_rebalancing_contract(self) -> None:
        """Test dynamic rebalancing contract"""
        selector = StrategySelector()

        # Mock current portfolio and market conditions
        current_portfolio = {"momentum": 0.4, "mean_reversion": 0.6}
        market_conditions = {
            "volatility_regime": "high",
            "trend_strength": 0.3,
            "market_sentiment": "bearish",
        }

        # Test rebalancing decision
        rebalance_decision = selector.should_rebalance(current_portfolio, market_conditions)

        # Verify rebalancing decision structure
        assert isinstance(rebalance_decision, dict), "Rebalance decision should be dict"

        expected_fields = ["should_rebalance", "new_weights", "rebalance_reason", "urgency_score"]
        for field in expected_fields:
            assert field in rebalance_decision, f"Missing field in rebalance decision: {field}"

    def test_strategy_ranking_contract(self) -> None:
        """Test strategy ranking contract"""
        selector = StrategySelector()

        # Mock strategy performance metrics
        strategy_metrics = {
            "momentum": {"return": 0.12, "risk": 0.18, "sharpe": 0.67},
            "mean_reversion": {"return": 0.08, "risk": 0.12, "sharpe": 0.67},
            "trend_following": {"return": 0.15, "risk": 0.22, "sharpe": 0.68},
        }

        # Test strategy ranking
        rankings = selector.rank_strategies(strategy_metrics)

        # Verify ranking structure
        assert isinstance(rankings, list), "Strategy rankings should be list"
        assert len(rankings) == len(strategy_metrics), "Rankings should include all strategies"

        # Verify ranking elements
        for rank_item in rankings:
            assert isinstance(rank_item, dict), "Rank item should be dict"
            assert "strategy" in rank_item, "Rank item missing strategy field"
            assert "score" in rank_item, "Rank item missing score field"
            assert "rank" in rank_item, "Rank item missing rank field"

    def test_correlation_analysis_contract(self) -> None:
        """Test correlation analysis contract"""
        selector = StrategySelector()

        # Mock strategy returns for correlation analysis
        strategy_returns = pd.DataFrame(
            {
                "momentum": np.random.randn(100) * 0.01,
                "mean_reversion": np.random.randn(100) * 0.008,
                "trend_following": np.random.randn(100) * 0.012,
                "arbitrage": np.random.randn(100) * 0.005,
            }
        )

        # Test correlation analysis
        correlation_analysis = selector.analyze_correlations(strategy_returns)

        # Verify correlation analysis structure
        assert isinstance(correlation_analysis, dict), "Correlation analysis should be dict"

        expected_fields = ["correlation_matrix", "diversification_ratio", "cluster_analysis"]
        for field in expected_fields:
            assert field in correlation_analysis, f"Missing field in correlation analysis: {field}"

    def test_market_regime_detection_contract(self) -> None:
        """Test market regime detection contract"""
        selector = StrategySelector()

        # Mock market data
        market_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=100, freq="D"),
                "price": np.random.randn(100).cumsum() + 1000,
                "volume": np.random.randint(1000, 10000, 100),
                "volatility": np.random.rand(100) * 0.05,
            }
        )

        # Test market regime detection
        regime_detection = selector.detect_market_regime(market_data)

        # Verify regime detection structure
        assert isinstance(regime_detection, dict), "Regime detection should be dict"

        expected_fields = [
            "current_regime",
            "regime_probability",
            "regime_history",
            "transition_signals",
        ]
        for field in expected_fields:
            assert field in regime_detection, f"Missing field in regime detection: {field}"

    def test_data_validation_contract(self) -> None:
        """Test data validation contract"""
        selector = StrategySelector()

        # Test valid data validation
        valid_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=10, freq="D"),
                "returns": np.random.randn(10) * 0.01,
                "strategy_signals": np.random.choice([0, 1], 10),
            }
        )

        assert selector.validate_data(valid_data), "Valid data should pass validation"

        # Test invalid data validation
        invalid_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=10, freq="D"),
                "returns": [None] * 10,  # Invalid returns
            }
        )

        assert not selector.validate_data(invalid_data), "Invalid data should fail validation"

    def test_create_strategy_selector_contract(self) -> None:
        """Test create_strategy_selector type checking"""
        from strategies.strategy_selector_factory import create_strategy_selector

        # Test valid selector creation
        selector = create_strategy_selector(
            selector_type="adaptive", config={"risk_tolerance": 0.15}
        )

        assert isinstance(selector, StrategySelector), "Should return StrategySelector instance"

        # Test invalid selector type
        with pytest.raises((ValueError, TypeError)):
            create_strategy_selector(selector_type="invalid_type", config={})


if __name__ == "__main__":
    pytest.main([__file__])

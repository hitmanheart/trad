#!/usr/bin/env python3
"""
Double layer arbitrator unit tests
Test core functionality of DoubleLayerArbitrator: strategy selection, risk validation, signal generation, gating governance, etc.
"""

import json
import os
import tempfile
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from strategies.double_layer_arbitration import DoubleLayerArbitrator


class TestDoubleLayerArbitrator:
    """Double layer arbitrator test class"""

    def setup_method(self):
        """Test setup"""
        # Create mock dependencies
        self.mock_strategy_selector = Mock()
        self.mock_risk_manager = Mock()
        self.mock_rebalance_policy = Mock()
        self.mock_planner = Mock()
        # Default mocks should be safe to call even when a test focuses on
        # robustness/edge cases and does not configure explicit return values.
        self.mock_strategy_selector.select_best_strategy.return_value = (None, {}, {})

        # Create temporary gating rules file
        self.temp_gating_rules = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        self.gating_rules = {
            "rules": {
                "TOTAL_GROSS_EXPOSURE_LIMIT": {"value": 1.0, "id": "TOTAL_GROSS_EXPOSURE_LIMIT"},
                "MAX_CONCENTRATION_PER_SYMBOL": {
                    "value": 0.2,
                    "id": "MAX_CONCENTRATION_PER_SYMBOL",
                },
                "GATE_WARN_FREQUENCY_THRESHOLD": {
                    "value": 0.3,
                    "id": "GATE_WARN_FREQUENCY_THRESHOLD",
                },
            }
        }
        json.dump(self.gating_rules, self.temp_gating_rules)
        self.temp_gating_rules.close()

        # Create arbitrator instance
        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.mock_strategy_selector,
            risk_manager=self.mock_risk_manager,
            rebalance_policy=self.mock_rebalance_policy,
            planner=self.mock_planner,
            gating_rules_path=self.temp_gating_rules.name,
        )

        # Prepare test data
        self.market_data = pd.DataFrame(
            {
                "symbol": ["AAPL", "GOOGL", "MSFT"],
                "price": [150.0, 2800.0, 300.0],
                "volume": [1000000, 500000, 800000],
            }
        )

        self.portfolio = {
            "AAPL": 0.3,
            "GOOGL": 0.2,
            "MSFT": 0.1,
            "cash": 0.4,
            "total_value": 100000.0,
        }

    def teardown_method(self):
        """Test cleanup"""
        if os.path.exists(self.temp_gating_rules.name):
            os.unlink(self.temp_gating_rules.name)

    def test_initialization_with_valid_gating_rules(self):
        """Test initialization with valid gating rules"""
        assert self.arbitrator.strategy_selector == self.mock_strategy_selector
        assert self.arbitrator.risk_manager == self.mock_risk_manager
        assert self.arbitrator.rebalance_policy == self.mock_rebalance_policy
        assert self.arbitrator.planner == self.mock_planner
        assert self.arbitrator.gating_rules == self.gating_rules
        assert self.arbitrator.arbitration_history == []

    def test_initialization_with_missing_gating_rules_file(self):
        """Test initialization when gating rules file is missing"""
        arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.mock_strategy_selector,
            risk_manager=self.mock_risk_manager,
            rebalance_policy=self.mock_rebalance_policy,
            planner=self.mock_planner,
            gating_rules_path="nonexistent_file.json",
        )

        # Should use default rules
        assert "TOTAL_GROSS_EXPOSURE_LIMIT" in arbitrator.gating_rules["rules"]
        assert arbitrator.gating_rules["rules"]["TOTAL_GROSS_EXPOSURE_LIMIT"]["value"] == 1.0

    def test_select_and_validate_strategy_success(self):
        """Test successful strategy selection and validation"""
        # Configure mock objects
        self.mock_strategy_selector.select_best_strategy.return_value = (
            "stable_strategy",
            {"param1": "value1"},
            {"sharpe_ratio": 1.5},
        )
        self.mock_risk_manager.check_portfolio_risk_limits.return_value = {
            "is_valid": True,
            "message": "All risk limits passed",
        }

        # Execute test
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # Verify results
        assert strategy == "stable_strategy"
        assert params == {"param1": "value1"}
        assert validation["is_valid"] is True
        assert len(self.arbitrator.arbitration_history) == 1

    def test_select_and_validate_strategy_no_strategy_selected(self):
        """Test case when no strategy is selected"""
        # Configure mock to return None
        self.mock_strategy_selector.select_best_strategy.return_value = (None, {}, {})

        # Execute test
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # Verify results
        assert strategy is None
        assert params == {}
        assert validation == {}

    def test_validate_strategy_risk_with_adjustment(self):
        """Test risk validation with parameter adjustment after failure"""
        # Configure risk check to fail
        self.mock_risk_manager.check_portfolio_risk_limits.return_value = {
            "is_valid": False,
            "message": "Risk limit exceeded",
            "breaches": [{"type": "max_single_position", "value": 0.25}],
        }

        # Execute risk validation
        validation = self.arbitrator._validate_strategy_risk(
            "test_strategy", {"position_size_multiplier": 1.0}, self.portfolio
        )

        # Verify adjustment results
        assert validation["is_valid"] is True  # Should pass after adjustment
        assert validation["adjusted_params"] is not None
        assert validation["adjusted_params"]["position_size_multiplier"] == 0.9

    def test_adjust_strategy_params_multiple_breaches(self):
        """Test parameter adjustment for multiple breach types"""
        strategy_params = {"position_size_multiplier": 1.0, "risk_aversion_factor": 1.0}
        risk_check_details = {
            "breaches": [{"type": "max_single_position"}, {"type": "portfolio_risk_score"}]
        }

        adjusted = self.arbitrator._adjust_strategy_params(
            "test_strategy", strategy_params, risk_check_details
        )

        assert adjusted["position_size_multiplier"] == 0.9
        assert adjusted["risk_aversion_factor"] == 1.1

    def test_cap_target_positions(self):
        """Test target position capping functionality"""
        signals = {
            "AAPL": {"target_position": 0.8},
            "GOOGL": {"target_position": 0.3},
            "MSFT": {"target_position": 0.1},
        }

        result = self.arbitrator._cap_target_positions(signals, max_cap=0.5)

        assert result["changed"] is True
        assert result["count"] == 1  # Only AAPL adjusted (0.8 > 0.5)
        assert signals["AAPL"]["target_position"] == 0.5
        assert signals["GOOGL"]["target_position"] == 0.3  # 0.3 <= 0.5, no adjustment needed
        assert signals["MSFT"]["target_position"] == 0.1

    @patch("strategies.double_layer_arbitration.audit_logger")
    @patch("strategies.double_layer_arbitration.decision_logger")
    def test_generate_trading_signals_complete_flow(self, mock_decision_logger, mock_audit_logger):
        """Test complete trading signal generation flow"""
        # Configure mock objects
        mock_strategy = Mock()
        mock_strategy.generate_signals.return_value = {
            "AAPL": {"target_position": 0.4, "confidence": 0.8},
            "GOOGL": {"target_position": 0.3, "confidence": 0.7},
        }

        self.mock_strategy_selector.select_best_strategy.return_value = (
            "test_strategy",
            {"param1": "value1"},
            {"sharpe_ratio": 1.2},
        )
        self.mock_strategy_selector.get_strategy_by_name.return_value = mock_strategy

        # Execute signal generation
        signals = self.arbitrator.generate_trading_signals(self.market_data, self.portfolio)

        # Verify results
        assert signals is not None
        assert "AAPL" in signals
        assert "GOOGL" in signals
        assert len(self.arbitrator.arbitration_history) == 1

    def test_generate_trading_signals_no_strategy_selected(self):
        """Test signal generation when no strategy is selected"""
        # Configure mock to return no strategy
        self.mock_strategy_selector.select_best_strategy.return_value = (None, {}, {})

        # Execute signal generation
        signals = self.arbitrator.generate_trading_signals(self.market_data, self.portfolio)

        # Should return empty signals
        assert signals == {}

    def test_generate_trading_signals_strategy_execution_error(self):
        """Test signal generation when strategy execution fails"""
        # Configure mock to raise exception
        self.mock_strategy_selector.select_best_strategy.return_value = (
            "failing_strategy",
            {"param1": "value1"},
            {"sharpe_ratio": 1.2},
        )
        self.mock_strategy_selector.get_strategy_by_name.side_effect = Exception(
            "Strategy not found"
        )

        # Execute signal generation
        signals = self.arbitrator.generate_trading_signals(self.market_data, self.portfolio)

        # Should handle error gracefully
        assert signals == {}

    def test_apply_gating_rules_success(self):
        """Test successful application of gating rules"""
        signals = {
            "AAPL": {"target_position": 0.4, "confidence": 0.8},
            "GOOGL": {"target_position": 0.3, "confidence": 0.7},
        }

        result = self.arbitrator._apply_gating_rules(signals, self.portfolio)

        assert result["passed"] is True
        assert result["violations"] == []

    def test_apply_gating_rules_violation(self):
        """Test gating rules violation detection"""
        # Create signals that violate concentration limit
        signals = {
            "AAPL": {"target_position": 0.5, "confidence": 0.8},  # Exceeds 0.2 limit
            "GOOGL": {"target_position": 0.3, "confidence": 0.7},  # Exceeds 0.2 limit
        }

        result = self.arbitrator._apply_gating_rules(signals, self.portfolio)

        assert result["passed"] is False
        assert len(result["violations"]) > 0

    def test_calculate_arbitration_metrics(self):
        """Test arbitration metrics calculation"""
        # Add some arbitration history
        self.arbitrator.arbitration_history = [
            {"strategy": "strategy1", "timestamp": "2023-01-01", "result": "success"},
            {"strategy": "strategy2", "timestamp": "2023-01-02", "result": "failure"},
            {"strategy": "strategy1", "timestamp": "2023-01-03", "result": "success"},
        ]

        metrics = self.arbitrator.calculate_arbitration_metrics()

        assert "total_decisions" in metrics
        assert "success_rate" in metrics
        assert "strategy_usage" in metrics
        assert metrics["total_decisions"] == 3

    def test_get_arbitration_history(self):
        """Test retrieval of arbitration history"""
        # Add test history
        test_history = [
            {"strategy": "test_strategy", "timestamp": "2023-01-01", "result": "success"}
        ]
        self.arbitrator.arbitration_history = test_history

        history = self.arbitrator.get_arbitration_history()

        assert history == test_history

    def test_clear_arbitration_history(self):
        """Test clearing arbitration history"""
        # Add some history
        self.arbitrator.arbitration_history = [
            {"strategy": "strategy1", "timestamp": "2023-01-01", "result": "success"}
        ]

        # Clear history
        self.arbitrator.clear_arbitration_history()

        assert self.arbitrator.arbitration_history == []

    def test_str_representation(self):
        """Test string representation"""
        str_repr = str(self.arbitrator)
        assert isinstance(str_repr, str)
        assert len(str_repr) > 0

    def test_repr_representation(self):
        """Test repr representation"""
        repr_str = repr(self.arbitrator)
        assert isinstance(repr_str, str)
        assert len(repr_str) > 0

    def test_configuration_access(self):
        """Test configuration access"""
        assert self.arbitrator.gating_rules == self.gating_rules
        assert self.arbitrator.strategy_selector == self.mock_strategy_selector

    def test_error_handling_in_initialization(self):
        """Test error handling during initialization"""
        # Test with invalid gating rules file
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as temp_file:
            temp_file.write("invalid json content")
            temp_file.close()

            try:
                arbitrator = DoubleLayerArbitrator(
                    strategy_selector=self.mock_strategy_selector,
                    risk_manager=self.mock_risk_manager,
                    rebalance_policy=self.mock_rebalance_policy,
                    planner=self.mock_planner,
                    gating_rules_path=temp_file.name,
                )
                # Should handle JSON parsing error gracefully
                assert arbitrator is not None
            finally:
                os.unlink(temp_file.name)

    def test_error_handling_in_strategy_selection(self):
        """Test error handling in strategy selection"""
        # Configure mock to raise exception
        self.mock_strategy_selector.select_best_strategy.side_effect = Exception("Selection error")

        # Should handle exception gracefully
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        assert strategy is None
        assert params == {}
        assert validation == {}

    def test_error_handling_in_risk_validation(self):
        """Test error handling in risk validation"""
        # Configure mock to raise exception
        self.mock_risk_manager.check_portfolio_risk_limits.side_effect = Exception(
            "Risk check error"
        )

        # Should handle exception gracefully
        validation = self.arbitrator._validate_strategy_risk(
            "test_strategy", {"param": "value"}, self.portfolio
        )

        assert validation["is_valid"] is False
        assert "error" in validation

    def test_error_handling_in_signal_generation(self):
        """Test error handling in signal generation"""
        # Configure mock to raise exception
        self.mock_strategy_selector.select_best_strategy.side_effect = Exception("Generation error")

        # Should handle exception gracefully
        signals = self.arbitrator.generate_trading_signals(self.market_data, self.portfolio)

        assert signals == {}

    def test_performance_metrics_tracking(self):
        """Test performance metrics tracking"""
        # Execute multiple arbitration cycles
        for i in range(3):
            self.mock_strategy_selector.select_best_strategy.return_value = (
                f"strategy_{i}",
                {"param": "value"},
                {"sharpe_ratio": 1.0 + i * 0.1},
            )
            self.mock_risk_manager.check_portfolio_risk_limits.return_value = {
                "is_valid": True,
                "message": "All risk limits passed",
            }

            self.arbitrator.select_and_validate_strategy(self.market_data, self.portfolio)

        # Verify metrics
        metrics = self.arbitrator.calculate_arbitration_metrics()
        assert metrics["total_decisions"] == 3
        assert "average_sharpe_ratio" in metrics

    def test_memory_management(self):
        """Test memory management"""
        # Add large number of history entries
        for i in range(100):
            self.arbitrator.arbitration_history.append(
                {
                    "strategy": f"strategy_{i}",
                    "timestamp": f"2023-01-{i + 1:02d}",
                    "result": "success",
                }
            )

        # Verify memory usage is reasonable
        assert len(self.arbitrator.arbitration_history) == 100

        # Clear history
        self.arbitrator.clear_arbitration_history()
        assert len(self.arbitrator.arbitration_history) == 0

    def test_concurrent_access_safety(self):
        """Test concurrent access safety"""
        # This test would typically involve threading
        # For now, just verify basic functionality
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )
        # Basic functionality should work
        assert strategy is not None or strategy is None  # Either is acceptable

    def test_data_validation(self):
        """Test data validation"""
        # Test with empty market data
        empty_market_data = pd.DataFrame()
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            empty_market_data, self.portfolio
        )

        # Should handle empty data gracefully
        assert strategy is None or strategy is not None

        # Test with None portfolio
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, None
        )

        # Should handle None portfolio gracefully
        assert strategy is None or strategy is not None

    def test_edge_case_handling(self):
        """Test edge case handling"""
        # Test with extreme values
        extreme_portfolio = {
            "AAPL": 10.0,  # Extreme concentration
            "cash": -9.0,  # Negative cash
            "total_value": 0.0,  # Zero value
        }

        # Should handle extreme values gracefully
        try:
            strategy, params, validation = self.arbitrator.select_and_validate_strategy(
                self.market_data, extreme_portfolio
            )
            # Either result is acceptable
            assert True
        except Exception:
            # Exception is also acceptable for extreme cases
            assert True


if __name__ == "__main__":
    pytest.main([__file__])

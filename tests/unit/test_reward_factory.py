#!/usr/bin/env python3
"""Reward factory tests."""

from unittest.mock import patch

import pytest
from zcore.rewards.reward_factory import (
    RewardFactory,
    RewardType,
    create_reward_function,
    get_available_reward_functions,
)


class TestRewardFactoryBasic:
    """Test basic reward factory functionality."""

    def test_create_max_drawdown_reward(self):
        """Test create max drawdown reward function."""
        reward_func = RewardFactory.create_reward_function(RewardType.MAX_DRAWDOWN)

        # Verify function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "max_drawdown_reward"

        # Test function execution
        portfolio_values = [100, 90, 95, 85, 100]
        result = reward_func(portfolio_values)
        assert isinstance(result, float)

    def test_create_sharpe_ratio_reward(self):
        """Test create Sharpe ratio reward function."""
        reward_func = RewardFactory.create_reward_function(RewardType.SHARPE_RATIO)

        # Verify function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "sharpe_ratio_reward"

        # Test function execution
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        result = reward_func(returns)
        assert isinstance(result, float)

    def test_create_calmar_ratio_reward(self):
        """Test create Calmar ratio reward function."""
        reward_func = RewardFactory.create_reward_function(RewardType.CALMAR_RATIO)

        # Verify function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "calmar_ratio_reward"

        # Test function execution
        portfolio_values = [100, 110, 105, 120, 115]
        result = reward_func(portfolio_values)
        assert isinstance(result, float)

    def test_create_volatility_reward(self):
        """Test create volatility reward function."""
        reward_func = RewardFactory.create_reward_function(RewardType.VOLATILITY)

        # Verify function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "volatility_reward"

        # Test function execution
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        result = reward_func(returns)
        assert isinstance(result, float)

    def test_create_cumulative_return_reward(self):
        """Test create cumulative return reward function."""
        reward_func = RewardFactory.create_reward_function(RewardType.CUMULATIVE_RETURN)

        # Verify function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "cumulative_return_reward"

        # Test function execution
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        result = reward_func(returns)
        assert isinstance(result, float)


class TestRewardFactoryAdvanced:
    """Test advanced reward factory functionality."""

    def test_create_custom_reward_with_params(self):
        """Test create custom reward function with parameters."""
        # Test with custom parameters
        custom_params = {"window_size": 20, "risk_free_rate": 0.02, "normalize": True}

        reward_func = RewardFactory.create_reward_function(RewardType.SHARPE_RATIO, **custom_params)

        # Verify function creation with parameters
        assert callable(reward_func)
        assert reward_func.__name__ == "sharpe_ratio_reward"

        # Test function execution with parameters
        returns = [0.01, -0.02, 0.03, -0.01, 0.02] * 5  # Extend to test window
        result = reward_func(returns)
        assert isinstance(result, float)

    def test_create_composite_reward(self):
        """Test create composite reward function."""
        # Test composite reward creation
        components = [(RewardType.SHARPE_RATIO, 0.6), (RewardType.MAX_DRAWDOWN, 0.4)]

        reward_func = RewardFactory.create_composite_reward(components)

        # Verify composite function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "composite_reward"

        # Test composite function execution
        portfolio_data = {
            "returns": [0.01, -0.02, 0.03, -0.01, 0.02],
            "portfolio_values": [100, 90, 95, 85, 100],
        }
        result = reward_func(portfolio_data)
        assert isinstance(result, float)

    def test_create_weighted_reward(self):
        """Test create weighted reward function."""
        # Test weighted reward creation
        base_reward = RewardType.CUMULATIVE_RETURN
        weights = [0.3, 0.4, 0.3]  # Different weights for different periods

        reward_func = RewardFactory.create_weighted_reward(base_reward, weights)

        # Verify weighted function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "weighted_cumulative_return_reward"

        # Test weighted function execution
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        result = reward_func(returns)
        assert isinstance(result, float)


class TestRewardFactoryEdgeCases:
    """Test reward factory edge cases."""

    def test_create_invalid_reward_type(self):
        """Test create invalid reward type."""
        with pytest.raises(ValueError):
            RewardFactory.create_reward_function("INVALID_REWARD_TYPE")

    def test_create_reward_with_invalid_params(self):
        """Test create reward with invalid parameters."""
        # Test with invalid parameter types
        invalid_params = {
            "window_size": "invalid",  # Should be int
            "risk_free_rate": "high",  # Should be float
        }

        with pytest.raises((TypeError, ValueError)):
            RewardFactory.create_reward_function(RewardType.SHARPE_RATIO, **invalid_params)

    def test_create_reward_with_empty_data(self):
        """Test create reward with empty data."""
        reward_func = RewardFactory.create_reward_function(RewardType.CUMULATIVE_RETURN)

        # Test with empty data
        empty_returns = []
        result = reward_func(empty_returns)
        assert result == 0.0  # Should handle empty data gracefully

    def test_create_reward_with_single_data_point(self):
        """Test create reward with single data point."""
        reward_func = RewardFactory.create_reward_function(RewardType.VOLATILITY)

        # Test with single data point
        single_return = [0.01]
        result = reward_func(single_return)
        assert isinstance(result, float)
        assert result == 0.0  # Volatility of single point should be 0

    @patch("zcore.rewards.reward_factory.logger")
    def test_reward_creation_error_handling(self, mock_logger):
        """Test reward creation error handling."""
        # Mock internal function to raise exception
        with patch.object(
            RewardFactory, "_create_sharpe_ratio_reward", side_effect=Exception("Test error")
        ):
            with pytest.raises(Exception, match="Test error"):
                RewardFactory.create_reward_function(RewardType.SHARPE_RATIO)

            # Verify error logging
            mock_logger.error.assert_called()


class TestRewardFactoryValidation:
    """Test reward factory validation."""

    def test_validate_reward_parameters_valid(self):
        """Test valid reward parameters validation."""
        valid_params = {"window_size": 20, "risk_free_rate": 0.02, "normalize": True}

        # Should not raise exception
        RewardFactory._validate_reward_parameters(RewardType.SHARPE_RATIO, valid_params)

    def test_validate_reward_parameters_invalid(self):
        """Test invalid reward parameters validation."""
        invalid_params = {
            "window_size": -10,  # Negative window size
            "risk_free_rate": -0.05,  # Negative risk-free rate
        }

        with pytest.raises(ValueError):
            RewardFactory._validate_reward_parameters(RewardType.SHARPE_RATIO, invalid_params)

    def test_validate_composite_weights_valid(self):
        """Test valid composite weights validation."""
        valid_components = [(RewardType.SHARPE_RATIO, 0.6), (RewardType.MAX_DRAWDOWN, 0.4)]

        # Should not raise exception
        RewardFactory._validate_composite_weights(valid_components)

    def test_validate_composite_weights_invalid(self):
        """Test invalid composite weights validation."""
        invalid_components = [
            (RewardType.SHARPE_RATIO, 0.6),
            (RewardType.MAX_DRAWDOWN, 0.5),  # Sum > 1.0
        ]

        with pytest.raises(ValueError):
            RewardFactory._validate_composite_weights(invalid_components)


class TestConvenienceFunctions:
    """Test convenience functions."""

    def test_create_reward_function_convenience(self):
        """Test convenience reward creation function."""
        reward_func = create_reward_function("sharpe_ratio")

        # Verify function creation
        assert callable(reward_func)
        assert reward_func.__name__ == "sharpe_ratio_reward"

        # Test function execution
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        result = reward_func(returns)
        assert isinstance(result, float)

    def test_create_reward_function_with_params(self):
        """Test convenience reward creation with parameters."""
        params = {"window_size": 10, "risk_free_rate": 0.01}
        reward_func = create_reward_function("max_drawdown", **params)

        # Verify function creation with parameters
        assert callable(reward_func)

        # Test function execution
        portfolio_values = [100, 90, 95, 85, 100]
        result = reward_func(portfolio_values)
        assert isinstance(result, float)

    def test_get_available_reward_functions(self):
        """Test get available reward functions."""
        available_funcs = get_available_reward_functions()

        # Verify function list
        assert isinstance(available_funcs, list)
        assert len(available_funcs) > 0

        # Verify function names
        expected_funcs = [
            "sharpe_ratio",
            "max_drawdown",
            "calmar_ratio",
            "volatility",
            "cumulative_return",
        ]
        for func in expected_funcs:
            assert func in available_funcs

    def test_create_reward_function_case_insensitive(self):
        """Test case insensitive reward function creation."""
        # Test uppercase
        reward_func_upper = create_reward_function("SHARPE_RATIO")

        # Test lowercase
        reward_func_lower = create_reward_function("sharpe_ratio")

        # Test mixed case
        reward_func_mixed = create_reward_function("Sharpe_Ratio")

        # All should create the same function
        assert callable(reward_func_upper)
        assert callable(reward_func_lower)
        assert callable(reward_func_mixed)

        # Test function execution consistency
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        result_upper = reward_func_upper(returns)
        result_lower = reward_func_lower(returns)
        result_mixed = reward_func_mixed(returns)

        assert result_upper == result_lower == result_mixed


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

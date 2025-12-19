"""
E2E integration tests for reward system
Test the complete integration of the reward function abstraction layer with the existing system,
Verify the complete process from data input to reward calculation output."""

import tempfile
from unittest.mock import Mock

import numpy as np
import pytest

from share.contracts.reward_function_contracts import (
    RewardCalculationContext,
)
from share.types.business_types import TraderType
from strategies.training_evaluator_selector import TrainingEvaluatorSelector
from strategies.training_manager import TrainingManager
from zcore.evaluation import (
    EnhancedRewardMechanism,
    RewardFunctionFactory,
    RewardFunctionRegistry,
)


class TestRewardSystemE2EIntegration:
    """E2E integration tests for reward system"""

    @pytest.fixture
    def setup_test_environment(self):
        """Set up test environment"""
        # Create temporary directory
        self.temp_dir = tempfile.mkdtemp()

        # Mock training manager
        self.mock_training_manager = Mock(spec=TrainingManager)
        self.mock_training_manager.models_path = self.temp_dir
        self.mock_training_manager.data_loader = Mock()
        self.mock_training_manager.stock_pool_manager = Mock()
        self.mock_training_manager.market_judge = Mock()
        self.mock_training_manager.traders = {
            "stable_trader": Mock(),
            "trend_trader": Mock(),
            "opportunistic_trader": Mock(),
        }

        # Set up stock pool
        self.mock_training_manager.stock_pool_manager.get_stock_pool.return_value = [
            "AAPL",
            "GOOGL",
            "MSFT",
            "TSLA",
            "AMZN",
        ]

        yield

        # Clean up temporary directory
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_complete_reward_system_workflow(self, setup_test_environment):
        """Test complete reward system workflow"""
        # 1. Create reward function factory
        factory = RewardFunctionFactory()

        # 2. Create reward function registry
        registry = RewardFunctionRegistry()

        # 3. Create reward functions for different trader types
        trader_types = [TraderType.STABLE, TraderType.TREND, TraderType.OPPORTUNISTIC]

        for trader_type in trader_types:
            reward_functions = factory.create_trader_type_rewards(trader_type)

            for reward_func in reward_functions:
                # Create configuration object
                config = factory.create_config(
                    name=reward_func.get_name(),  # Use actual function name
                    function_type=reward_func.get_type(),
                    weight=1.0,
                    trader_types=[trader_type],
                )
                registry.register(config, reward_func)

        # 4. Create enhanced reward mechanism
        enhanced_mechanism = EnhancedRewardMechanism()

        # 5. Register reward functions to mechanism
        for func_name in registry.list_functions():
            reward_func = registry.get_function(func_name)
            enhanced_mechanism.register_reward_function(reward_func)

        # 6. Create test data
        test_context = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={
                "returns": 0.05,
                "volatility": 0.15,
                "sharpe_ratio": 1.2,
                "max_drawdown": -0.1,
                "win_rate": 0.65,
                "gross_profit": 1000.0,
                "gross_loss": 500.0,
            },
            historical_data={
                "returns": [0.05, 0.03, -0.02, 0.08, 0.01, 0.06, -0.01, 0.04],
                "prices": [100, 105, 108, 106, 114, 115, 122, 121, 126],
                "volumes": [1000, 1100, 900, 1200, 1050, 980, 1020, 1080, 950],
            },
            metadata={"symbol": "AAPL", "period": "2024-01", "risk_free_rate": 0.02},
        )

        # 7. Calculate reward
        # EnhancedRewardMechanism.calculate_total_reward is backward-compatible and expects a metrics dict.
        total_reward = enhanced_mechanism.calculate_total_reward(test_context.performance_metrics)

        # 8. Verify results
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # 9. Verify reward breakdown
        reward_breakdown = enhanced_mechanism.get_reward_breakdown(test_context.performance_metrics)

        assert isinstance(reward_breakdown, dict)
        assert "total_reward" in reward_breakdown
        assert "new_system" in reward_breakdown

        new_system = reward_breakdown["new_system"]
        assert new_system["enabled"] is True
        assert isinstance(new_system["functions"], dict)
        assert len(new_system["functions"]) > 0

        for function_name, details in new_system["functions"].items():
            assert isinstance(function_name, str)
            assert isinstance(details, dict)
            assert isinstance(details.get("value"), (int, float))
            assert not np.isnan(details["value"])
            assert not np.isinf(details["value"])

    def test_training_evaluator_selector_integration(self, setup_test_environment):
        """Test integration with TrainingEvaluatorSelector"""
        # Create TrainingEvaluatorSelector instance
        selector = TrainingEvaluatorSelector(self.mock_training_manager)

        # Verify enhanced reward mechanism is used
        assert hasattr(selector, "reward_mechanism")
        assert selector.reward_mechanism is not None

        # Mock evaluation data
        mock_evaluation_data = {
            "stable_trader": {
                "returns": [0.05, 0.03, -0.02, 0.08, 0.01],
                "total_return": 0.15,
                "sharpe_ratio": 1.2,
                "max_drawdown": -0.05,
                "win_rate": 0.8,
                "profit_factor": 2.5,
            },
            "trend_trader": {
                "returns": [0.08, -0.01, 0.12, -0.03, 0.06],
                "total_return": 0.22,
                "sharpe_ratio": 1.5,
                "max_drawdown": -0.08,
                "win_rate": 0.6,
                "profit_factor": 3.2,
            },
            "opportunistic_trader": {
                "returns": [0.15, -0.05, 0.20, -0.08, 0.12],
                "total_return": 0.34,
                "sharpe_ratio": 1.8,
                "max_drawdown": -0.12,
                "win_rate": 0.6,
                "profit_factor": 2.8,
            },
        }

        # Test model selection
        best_models = selector.select_best_models(mock_evaluation_data)

        # Verify selection results
        assert isinstance(best_models, dict)
        if best_models:  # If there are results
            assert "overall" in best_models
            assert "performance" in best_models
            assert "ranking" in best_models

            # Verify ranking is sorted by score in descending order
            ranking = best_models["ranking"]
            scores = list(ranking.values())
            assert scores == sorted(scores, reverse=True)

    def test_multi_trader_type_reward_calculation(self, setup_test_environment):
        """Test reward calculation for multiple trader types"""
        factory = RewardFunctionFactory()
        EnhancedRewardMechanism()

        # Create specialized reward functions for each trader type

        # Test data scenarios
        test_scenarios = {
            TraderType.STABLE: {
                "returns": [0.02, 0.03, 0.01, 0.02, 0.03, 0.02, 0.01],  # Low volatility
                "expected_preference": "stable_performance",
            },
            TraderType.TREND: {
                "returns": [0.05, 0.08, 0.06, 0.07, 0.09, 0.05, 0.06],  # Trending
                "expected_preference": "trend_following",
            },
            TraderType.OPPORTUNISTIC: {
                "returns": [0.15, -0.05, 0.20, -0.08, 0.25, -0.03, 0.18],  # High volatility
                "expected_preference": "high_volatility",
            },
        }

        results = {}

        for trader_type, scenario in test_scenarios.items():
            # Create reward functions for this trader type
            reward_functions = factory.create_trader_type_rewards(trader_type)

            # Create dedicated reward mechanism and set correct trader type
            type_specific_mechanism = EnhancedRewardMechanism(trader_type=trader_type)
            for reward_func in reward_functions:
                type_specific_mechanism.register_reward_function(reward_func)

            # Create test context
            context_data = {
                "returns": scenario["returns"],
                "prices": [
                    100 * (1 + sum(scenario["returns"][: i + 1]))
                    for i in range(len(scenario["returns"]) + 1)
                ],
                "volumes": [1000] * (len(scenario["returns"]) + 1),
                "trader_type": trader_type,
                "risk_free_rate": 0.02,
            }

            # Calculate reward
            total_reward = type_specific_mechanism.calculate_total_reward(context_data)
            reward_breakdown = type_specific_mechanism.get_reward_breakdown(context_data)

            results[trader_type] = {
                "total_reward": total_reward,
                "breakdown": reward_breakdown,
            }

        # Verify results for each trader type
        for _trader_type, result in results.items():
            assert isinstance(result["total_reward"], float)
            assert not np.isnan(result["total_reward"])
            assert not np.isinf(result["total_reward"])
            assert isinstance(result["breakdown"], dict)
            assert len(result["breakdown"]) > 0

    def test_reward_system_error_handling(self, setup_test_environment):
        """Test error handling in reward system"""
        # Create reward mechanism
        mechanism = EnhancedRewardMechanism()

        # Test with invalid data
        invalid_context = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={
                "returns": None,  # Invalid value
                "volatility": 0.15,
                "sharpe_ratio": 1.2,
                "max_drawdown": -0.1,
                "win_rate": 0.65,
                "gross_profit": 1000.0,
                "gross_loss": 500.0,
            },
            historical_data={
                "returns": [0.05, 0.03, -0.02, 0.08, 0.01, 0.06, -0.01, 0.04],
                "prices": [100, 105, 108, 106, 114, 115, 122, 121, 126],
                "volumes": [1000, 1100, 900, 1200, 1050, 980, 1020, 1080, 950],
            },
            metadata={"symbol": "AAPL", "period": "2024-01", "risk_free_rate": 0.02},
        )

        # Should handle invalid data gracefully
        try:
            total_reward = mechanism.calculate_total_reward(invalid_context)
            # If no exception, verify result is valid
            assert isinstance(total_reward, float)
            assert not np.isnan(total_reward)
            assert not np.isinf(total_reward)
        except (ValueError, TypeError):
            # Expected exception for invalid data
            pass

    def test_reward_system_performance(self, setup_test_environment):
        """Test reward system performance"""
        # Create reward mechanism
        mechanism = EnhancedRewardMechanism()

        # Create large dataset for performance testing
        large_returns = [0.01 + np.random.normal(0, 0.02) for _ in range(1000)]
        large_prices = [100]
        for r in large_returns:
            large_prices.append(large_prices[-1] * (1 + r))
        large_volumes = [1000 + np.random.randint(-100, 100) for _ in range(1000)]

        large_context = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={
                "returns": sum(large_returns),
                "volatility": np.std(large_returns),
                "sharpe_ratio": np.mean(large_returns) / np.std(large_returns),
                "max_drawdown": -0.1,
                "win_rate": sum(1 for r in large_returns if r > 0) / len(large_returns),
                "gross_profit": 1000.0,
                "gross_loss": 500.0,
            },
            historical_data={
                "returns": large_returns,
                "prices": large_prices,
                "volumes": large_volumes,
            },
            metadata={"symbol": "AAPL", "period": "2024-01", "risk_free_rate": 0.02},
        )

        # Measure performance
        import time

        start_time = time.time()
        total_reward = mechanism.calculate_total_reward(large_context)
        end_time = time.time()

        # Verify result
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # Verify performance (should complete within reasonable time)
        execution_time = end_time - start_time
        assert execution_time < 5.0  # Should complete within 5 seconds

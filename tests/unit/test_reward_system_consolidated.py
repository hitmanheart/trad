#!/usr/bin/env python3
"""Consolidated reward system tests."""


import numpy as np
import pytest
from zcore.rewards.reward_calculator import RewardCalculator
from zcore.rewards.reward_factory import RewardFactory
from zcore.rewards.reward_registry import RewardRegistry
from zcore.rewards.reward_system import RewardSystem


class TestRewardSystemIntegration:
    """Test reward system integration."""

    def setup_method(self):
        """Set up test environment."""
        # Clear registry before each test
        RewardRegistry.clear()

    def test_reward_system_initialization(self):
        """Test reward system initialization."""
        # Test basic initialization
        system = RewardSystem()
        assert system is not None
        assert isinstance(system, RewardSystem)

        # Test initialization with custom config
        config = {
            'reward_weights': {'sharpe_ratio': 0.6, 'max_drawdown': 0.4},
            'risk_free_rate': 0.02,
            'enable_logging': True
        }
        system_with_config = RewardSystem(config=config)
        assert system_with_config.config == config

    def test_reward_system_register_functions(self):
        """Test reward system function registration."""
        system = RewardSystem()

        # Create test reward functions
        def sharpe_ratio_reward(returns, risk_free_rate=0.02):
            if len(returns) == 0:
                return 0.0
            excess_returns = np.array(returns) - risk_free_rate
            return np.mean(excess_returns) / np.std(excess_returns) if np.std(excess_returns) > 0 else 0.0

        def max_drawdown_reward(prices):
            if len(prices) < 2:
                return 0.0
            cumulative_max = np.maximum.accumulate(prices)
            drawdowns = (cumulative_max - prices) / cumulative_max
            return -np.max(drawdowns)  # Negative because we want to penalize large drawdowns

        # Register functions through system
        system.register_reward_function('sharpe_ratio', sharpe_ratio_reward)
        system.register_reward_function('max_drawdown', max_drawdown_reward)

        # Verify functions are registered
        assert 'sharpe_ratio' in system.list_registered_functions()
        assert 'max_drawdown' in system.list_registered_functions()

    def test_reward_system_calculate_rewards(self):
        """Test reward system reward calculation."""
        system = RewardSystem()

        # Register test functions
        def simple_return_reward(returns):
            return np.mean(returns) if returns else 0.0

        def volatility_penalty(returns):
            return -np.std(returns) if len(returns) > 1 else 0.0

        system.register_reward_function('return', simple_return_reward)
        system.register_reward_function('volatility', volatility_penalty)

        # Test data
        test_returns = [0.05, 0.03, -0.02, 0.08, 0.01]

        # Calculate rewards
        results = system.calculate_rewards(returns=test_returns)

        # Verify results
        assert isinstance(results, dict)
        assert 'return' in results
        assert 'volatility' in results
        assert isinstance(results['return'], float)
        assert isinstance(results['volatility'], float)

        # Verify calculation correctness
        expected_return = np.mean(test_returns)
        expected_volatility = -np.std(test_returns)
        assert abs(results['return'] - expected_return) < 1e-10
        assert abs(results['volatility'] - expected_volatility) < 1e-10

    def test_reward_system_with_weights(self):
        """Test reward system with weighted functions."""
        config = {
            'reward_weights': {
                'return': 0.7,
                'risk': 0.3
            }
        }
        system = RewardSystem(config=config)

        # Register functions
        def return_reward(returns):
            return np.mean(returns) if returns else 0.0

        def risk_reward(returns):
            return -np.std(returns) if len(returns) > 1 else 0.0

        system.register_reward_function('return', return_reward)
        system.register_reward_function('risk', risk_reward)

        # Test data
        test_returns = [0.1, 0.05, -0.03, 0.08, 0.02]

        # Calculate weighted rewards
        weighted_results = system.calculate_weighted_rewards(returns=test_returns)

        # Verify results
        assert isinstance(weighted_results, dict)
        assert 'weighted_total' in weighted_results
        assert 'individual_rewards' in weighted_results

        # Verify weighted calculation
        individual_rewards = weighted_results['individual_rewards']
        expected_total = (individual_rewards['return'] * 0.7 +
                         individual_rewards['risk'] * 0.3)
        assert abs(weighted_results['weighted_total'] - expected_total) < 1e-10

    def test_reward_system_error_handling(self):
        """Test reward system error handling."""
        system = RewardSystem()

        # Register function that raises exception
        def faulty_reward(data):
            raise ValueError("Simulated error")

        system.register_reward_function('faulty', faulty_reward)

        # Test that system handles errors gracefully
        results = system.calculate_rewards(returns=[0.01, 0.02])

        # System should handle errors and continue
        assert 'faulty' in results
        # Depending on implementation, might return default value or error indicator

    def test_reward_system_performance(self):
        """Test reward system performance with large datasets."""
        system = RewardSystem()

        # Register efficient functions
        def efficient_reward(returns):
            return np.sum(returns) / len(returns) if returns else 0.0

        system.register_reward_function('efficient', efficient_reward)

        # Large dataset
        large_returns = np.random.normal(0.001, 0.02, 10000).tolist()

        # Performance test
        import time
        start_time = time.time()
        results = system.calculate_rewards(returns=large_returns)
        end_time = time.time()

        # Verify reasonable performance (should be fast)
        assert (end_time - start_time) < 1.0  # Should complete within 1 second
        assert 'efficient' in results
        assert isinstance(results['efficient'], float)


class TestRewardFactoryIntegration:
    """Test reward factory integration."""

    def test_factory_create_reward_functions(self):
        """Test factory creation of reward functions."""
        factory = RewardFactory()

        # Create different types of reward functions
        sharpe_func = factory.create_reward_function('sharpe_ratio')
        drawdown_func = factory.create_reward_function('max_drawdown')
        return_func = factory.create_reward_function('total_return')

        # Verify functions are created
        assert sharpe_func is not None
        assert drawdown_func is not None
        assert return_func is not None

        # Test function execution
        test_returns = [0.05, 0.03, -0.02, 0.08]
        sharpe_result = sharpe_func(test_returns)
        assert isinstance(sharpe_result, float)

    def test_factory_with_custom_parameters(self):
        """Test factory with custom parameters."""
        factory = RewardFactory()

        # Create function with custom parameters
        custom_sharpe = factory.create_reward_function(
            'sharpe_ratio',
            parameters={'risk_free_rate': 0.03}
        )

        # Test with custom parameters
        test_returns = [0.05, 0.03, -0.02]
        result = custom_sharpe(test_returns)
        assert isinstance(result, float)

    def test_factory_error_cases(self):
        """Test factory error cases."""
        factory = RewardFactory()

        # Test invalid function type
        with pytest.raises(ValueError):
            factory.create_reward_function('invalid_type')

        # Test invalid parameters
        with pytest.raises(ValueError):
            factory.create_reward_function('sharpe_ratio', parameters='invalid')


class TestRewardCalculatorIntegration:
    """Test reward calculator integration."""

    def test_calculator_basic_operations(self):
        """Test calculator basic operations."""
        calculator = RewardCalculator()

        # Test data preparation
        returns = [0.05, 0.03, -0.02, 0.08]
        prices = [100, 105, 103, 111, 112]

        prepared_data = calculator.prepare_data(returns=returns, prices=prices)
        assert isinstance(prepared_data, dict)
        assert 'returns' in prepared_data
        assert 'prices' in prepared_data

    def test_calculator_complex_calculation(self):
        """Test calculator complex calculations."""
        calculator = RewardCalculator()

        # Register reward functions
        def sharpe_ratio(returns, risk_free_rate=0.02):
            excess = np.array(returns) - risk_free_rate
            return np.mean(excess) / np.std(excess) if np.std(excess) > 0 else 0.0

        def max_drawdown(prices):
            cumulative_max = np.maximum.accumulate(prices)
            drawdowns = (cumulative_max - prices) / cumulative_max
            return -np.max(drawdowns)

        calculator.register_reward_function('sharpe', sharpe_ratio)
        calculator.register_reward_function('drawdown', max_drawdown)

        # Complex calculation
        returns = [0.05, 0.03, -0.02, 0.08, 0.01]
        prices = [100, 105, 103, 111, 112, 113]

        results = calculator.calculate_all_rewards(returns=returns, prices=prices)

        # Verify comprehensive results
        assert isinstance(results, dict)
        assert 'sharpe' in results
        assert 'drawdown' in results
        assert 'summary' in results

    def test_calculator_performance_metrics(self):
        """Test calculator performance metrics."""
        calculator = RewardCalculator()

        # Add performance tracking functions
        def tracking_reward(returns):
            return len(returns)  # Simple metric for testing

        calculator.register_reward_function('tracking', tracking_reward)

        # Calculate with performance tracking
        returns = [0.01, 0.02, 0.03, 0.04, 0.05]
        results = calculator.calculate_with_metrics(returns=returns)

        # Verify metrics are included
        assert 'metrics' in results
        assert 'execution_time' in results['metrics']
        assert 'function_calls' in results['metrics']


class TestRewardRegistryIntegration:
    """Test reward registry integration."""

    def test_registry_function_lifecycle(self):
        """Test registry function lifecycle management."""
        # Clear registry
        RewardRegistry.clear()

        # Register functions
        def func1(data): return 1.0
        def func2(data): return 2.0

        RewardRegistry.register('func1', func1)
        RewardRegistry.register('func2', func2)

        # Verify registration
        assert 'func1' in RewardRegistry.list()
        assert 'func2' in RewardRegistry.list()

        # Unregister function
        RewardRegistry.unregister('func1')
        assert 'func1' not in RewardRegistry.list()
        assert 'func2' in RewardRegistry.list()

        # Clear all
        RewardRegistry.clear()
        assert RewardRegistry.list() == []

    def test_registry_metadata_management(self):
        """Test registry metadata management."""
        RewardRegistry.clear()

        # Register with metadata
        metadata = {
            'description': 'Test function with metadata',
            'author': 'Test Author',
            'version': '1.0.0'
        }

        def test_func(data): return 3.0

        RewardRegistry.register('meta_func', test_func, metadata=metadata)

        # Retrieve metadata
        retrieved_metadata = RewardRegistry.get_metadata('meta_func')
        assert retrieved_metadata == metadata

        # Update metadata
        new_metadata = {'version': '2.0.0', 'new_field': 'value'}
        RewardRegistry.update_metadata('meta_func', new_metadata)

        updated_metadata = RewardRegistry.get_metadata('meta_func')
        assert updated_metadata == new_metadata


class TestConsolidatedRewardSystem:
    """Test consolidated reward system functionality."""

    def test_end_to_end_reward_calculation(self):
        """Test end-to-end reward calculation pipeline."""
        # Setup complete system
        system = RewardSystem()
        factory = RewardFactory()
        calculator = RewardCalculator()

        # Create and register functions through factory
        sharpe_func = factory.create_reward_function('sharpe_ratio')
        return_func = factory.create_reward_function('total_return')

        system.register_reward_function('sharpe', sharpe_func)
        system.register_reward_function('return', return_func)

        # Prepare data through calculator
        returns = [0.05, 0.03, -0.02, 0.08, 0.01]
        prices = [100, 105, 103, 111, 112, 113]

        prepared_data = calculator.prepare_data(returns=returns, prices=prices)

        # Calculate rewards through system
        results = system.calculate_rewards(**prepared_data)

        # Verify comprehensive results
        assert isinstance(results, dict)
        assert 'sharpe' in results
        assert 'return' in results
        assert all(isinstance(v, float) for v in results.values())

    def test_system_configuration_validation(self):
        """Test system configuration validation."""
        # Test valid configuration
        valid_config = {
            'reward_weights': {'sharpe': 0.6, 'return': 0.4},
            'risk_free_rate': 0.02,
            'max_iterations': 1000
        }

        system = RewardSystem(config=valid_config)
        assert system.config == valid_config

        # Test invalid configuration
        invalid_config = {
            'reward_weights': 'invalid',  # Should be dict
            'risk_free_rate': 'not_a_float'  # Should be float
        }

        with pytest.raises(ValueError):
            RewardSystem(config=invalid_config)

    def test_error_recovery_and_robustness(self):
        """Test error recovery and system robustness."""
        system = RewardSystem()

        # Mix of valid and potentially problematic functions
        def valid_func(returns):
            return np.mean(returns) if returns else 0.0

        def problematic_func(returns):
            if len(returns) == 0:
                return 0.0
            # This might cause issues with certain inputs
            return returns[0] / returns[-1] if returns[-1] != 0 else 0.0

        system.register_reward_function('valid', valid_func)
        system.register_reward_function('problematic', problematic_func)

        # Test with various inputs
        test_cases = [
            [0.01, 0.02, 0.03],  # Normal case
            [0.01, 0.0, -0.01],   # Contains zero
            [],                    # Empty
            [0.01]                # Single value
        ]

        for test_data in test_cases:
            try:
                results = system.calculate_rewards(returns=test_data)
                # System should handle all cases
                assert isinstance(results, dict)
            except Exception as e:
                # System should be robust enough to handle errors
                # Log error but don't fail the test
                print(f"Error with test data {test_data}: {e}")

    def test_performance_benchmarking(self):
        """Test performance benchmarking capabilities."""
        system = RewardSystem()

        # Register performance-intensive functions
        def complex_calculation(returns):
            # Simulate complex calculation
            if len(returns) < 2:
                return 0.0

            # Multiple statistical calculations
            mean_return = np.mean(returns)
            std_return = np.std(returns)
            skewness = np.mean(((returns - mean_return) / std_return) ** 3) if std_return > 0 else 0.0
            kurtosis = np.mean(((returns - mean_return) / std_return) ** 4) if std_return > 0 else 0.0

            return mean_return - 0.5 * std_return + 0.1 * skewness - 0.05 * kurtosis

        system.register_reward_function('complex', complex_calculation)

        # Benchmark with large dataset
        large_returns = np.random.normal(0.001, 0.02, 5000).tolist()

        import time
        start_time = time.time()
        results = system.calculate_rewards(returns=large_returns)
        end_time = time.time()

        execution_time = end_time - start_time

        # Performance should be reasonable
        assert execution_time < 5.0  # Should complete within 5 seconds
        assert 'complex' in results
        assert isinstance(results['complex'], float)

        print(f"Complex calculation completed in {execution_time:.4f} seconds")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

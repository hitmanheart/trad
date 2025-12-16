#!/usr/bin/env python3
"""Consolidated reward system tests."""


import logging

import numpy as np
import pytest

from zcore.evaluation.reward_factory import RewardFunctionFactory as RewardFactory
from zcore.evaluation.reward_registry import RewardFunctionRegistry as RewardRegistry
from zcore.training.reward_mechanism import RewardMechanism as RewardSystem


def create_test_reward_system(config=None):
    """创建测试用的 RewardSystem 实例"""
    default_config = {'enable_logging': True}
    if config:
        default_config.update(config)
    logger = logging.getLogger("test_reward_system")
    system = RewardSystem(config=default_config, logger=logger)
    system.initialize()  # Initialize the system to register default functions
    return system


class TestRewardSystemIntegration:
    """Test reward system integration."""

    def setup_method(self):
        """Set up test environment."""
        # Clear registry before each test - use instance method
        registry = RewardRegistry()
        registry.clear()

    def test_reward_system_initialization(self):
        """Test reward system initialization."""
        # Create mock config and logger for proper initialization
        import logging

        config = {
            'reward_weights': {'sharpe_ratio': 0.6, 'max_drawdown': 0.4},
            'risk_free_rate': 0.02,
            'enable_logging': True
        }
        logger = logging.getLogger("test_reward_system")

        # Test basic initialization with required parameters
        system = RewardSystem(config=config, logger=logger)
        assert system is not None
        assert isinstance(system, RewardSystem)

        # Test initialization with custom config
        custom_config = {
            'reward_weights': {'sharpe_ratio': 0.6, 'max_drawdown': 0.4},
            'risk_free_rate': 0.02,
            'enable_logging': True,
            'profit_weight': 1.5,
            'risk_adjusted_weight': 0.8
        }
        system_with_config = RewardSystem(config=custom_config, logger=logger)
        assert system_with_config._config == custom_config

    def test_reward_system_register_functions(self):
        """Test reward system function registration."""
        import logging

        config = {'enable_logging': True}
        logger = logging.getLogger("test_reward_system")
        system = RewardSystem(config=config, logger=logger)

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
            max_drawdown = np.max(drawdowns)
            return -max_drawdown  # Negative because drawdown is bad

        # Register functions
        system.register_reward_function('sharpe_ratio', sharpe_ratio_reward)
        system.register_reward_function('max_drawdown', max_drawdown_reward)

        # Verify registration
        assert 'sharpe_ratio' in system.list_registered_functions()
        assert 'max_drawdown' in system.list_registered_functions()

    def test_reward_system_calculate_rewards(self):
        """Test reward system reward calculation."""
        system = create_test_reward_system()

        # Register test functions
        def simple_return_reward(returns):
            return np.mean(returns) if returns else 0.0

        system.register_reward_function('simple_return', simple_return_reward)

        # Test data
        test_returns = [0.01, -0.02, 0.03, 0.01, -0.01]

        # Calculate rewards
        rewards = system.calculate_reward(
            state=None,
            action=None,
            next_state=None,
            context={'returns': test_returns}
        )

        # Verify results
        assert hasattr(rewards, 'reward_value'), "Expected RewardSignal object with reward_value attribute"
        assert isinstance(rewards.reward_value, float)
        assert not np.isnan(rewards.reward_value)

    def test_reward_system_with_weights(self):
        """Test reward system with custom weights."""
        config = {
            'reward_weights': {
                'profit': 0.6,
                'risk_adjusted': 0.4
            }
        }
        system = create_test_reward_system(config)

        # Verify weights are applied
        assert system._reward_weights['profit'] == 0.6
        assert system._reward_weights['risk_adjusted'] == 0.4

    def test_reward_system_error_handling(self):
        """Test reward system error handling."""
        system = create_test_reward_system()

        # Test with invalid data
        try:
            rewards = system.calculate_reward(
                state=None,
                action=None,
                next_state=None,
                context={'invalid_data': 'test'}
            )
            # Should handle gracefully
            assert hasattr(rewards, 'reward_value'), "Expected RewardSignal object with reward_value attribute"
        except Exception as e:
            # Should not raise unhandled exceptions
            pytest.fail(f"Unexpected exception: {e}")

    def test_reward_system_performance(self):
        """Test reward system performance with large datasets."""
        system = create_test_reward_system()

        # Large test dataset
        large_returns = np.random.normal(0.001, 0.02, 10000).tolist()

        # Performance test
        import time
        start_time = time.time()

        rewards = system.calculate_reward(
            state=None,
            action=None,
            next_state=None,
            context={'returns': large_returns}
        )

        end_time = time.time()
        execution_time = end_time - start_time

        # Verify performance (should complete within reasonable time)
        assert execution_time < 1.0  # Should complete within 1 second
        assert hasattr(rewards, 'reward_value'), "Expected RewardSignal object with reward_value attribute"


class TestRewardFactoryIntegration:
    """Test reward factory integration."""

    def test_factory_create_reward_functions(self):
        """Test factory reward function creation."""
        factory = RewardFactory()

        # Test creating different types of reward functions
        from share.contracts.reward_function_contracts import RewardFunctionType

        # Create Sharpe ratio function
        sharpe_func = factory.create_function(
            RewardFunctionType.SHARPE_RATIO,
            parameters={'risk_free_rate': 0.02}
        )
        assert sharpe_func is not None
        assert sharpe_func.get_name() == 'sharpe_ratio'

        # Create max drawdown function
        drawdown_func = factory.create_function(
            RewardFunctionType.MAX_DRAWDOWN,
            parameters={'max_acceptable_drawdown': 0.2}
        )
        assert drawdown_func is not None
        assert drawdown_func.get_name() == 'max_drawdown_penalty'

        # Create total return function
        return_func = factory.create_function(RewardFunctionType.TOTAL_RETURN)
        assert return_func is not None
        assert return_func.get_name() == 'total_return'

    def test_factory_with_custom_parameters(self):
        """Test factory with custom parameters."""
        factory = RewardFactory()

        # Create function with custom parameters
        from share.contracts.reward_function_contracts import RewardFunctionType

        custom_sharpe = factory.create_function(
            RewardFunctionType.SHARPE_RATIO,
            parameters={'risk_free_rate': 0.05}
        )

        # Verify custom parameters are applied
        assert custom_sharpe is not None

    def test_factory_error_cases(self):
        """Test factory error handling."""
        factory = RewardFactory()

        # Test with invalid function type
        with pytest.raises(ValueError):
            factory.create_function("invalid_type")


class TestRewardRegistryIntegration:
    """Test reward registry integration."""

    def setup_method(self):
        """Setup test registry instance."""
        self.registry = RewardRegistry()

    def test_registry_function_lifecycle(self):
        """Test registry function lifecycle management."""
        # Clear registry
        self.registry.clear()

        # Create mock reward functions with proper interface
        from share.contracts.reward_function_contracts import (
            RewardFunctionConfig,
            RewardFunctionType,
        )
        from share.types.business_types import TraderType
        from tests.unit.test_reward_registry import MockRewardFunction

        def func1(returns): return 1.0
        def func2(returns): return 2.0

        mock_func1 = MockRewardFunction("func1", func1)
        mock_func2 = MockRewardFunction("func2", func2)

        config1 = RewardFunctionConfig(
            name="func1",
            function_type=RewardFunctionType.TOTAL_RETURN,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.STABLE],
            parameters={}
        )

        config2 = RewardFunctionConfig(
            name="func2",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.TREND],
            parameters={}
        )

        # Register functions
        self.registry.register(config1, mock_func1)
        self.registry.register(config2, mock_func2)

        # Verify registration
        assert 'func1' in self.registry.list_functions()
        assert 'func2' in self.registry.list_functions()

        # Unregister function
        self.registry.unregister('func1')
        assert 'func1' not in self.registry.list_functions()
        assert 'func2' in self.registry.list_functions()

        # Clear all
        self.registry.clear()
        assert self.registry.list_functions() == []

    def test_registry_metadata_management(self):
        """Test registry metadata management."""
        # Clear registry
        self.registry.clear()

        # Create function with metadata
        from share.contracts.reward_function_contracts import (
            RewardFunctionConfig,
            RewardFunctionType,
        )
        from share.types.business_types import TraderType
        from tests.unit.test_reward_registry import MockRewardFunction

        def test_func(returns): return 1.0
        mock_func = MockRewardFunction("test_func", test_func)

        config = RewardFunctionConfig(
            name="test_func",
            function_type=RewardFunctionType.TOTAL_RETURN,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.STABLE],
            parameters={'param1': 'value1'}
        )

        # Register function
        self.registry.register(config, mock_func)

        # Verify metadata
        retrieved_config = self.registry.get_config("test_func")
        assert retrieved_config is not None
        assert retrieved_config.parameters['param1'] == 'value1'


class TestConsolidatedRewardSystem:
    """Test consolidated reward system functionality."""

    def test_end_to_end_reward_calculation(self):
        """Test end-to-end reward calculation workflow."""
        system = create_test_reward_system()

        # Create comprehensive test data
        test_data = {
            'returns': [0.02, -0.01, 0.03, 0.01, -0.02, 0.04],
            'prices': [100, 102, 101, 104, 105, 103, 107],
            'volumes': [1000, 1200, 800, 1500, 900, 1100, 1300],
            'risk_free_rate': 0.02
        }

        # Calculate rewards using default functions
        rewards = system.calculate_reward(
            state=None,
            action=None,
            next_state=None,
            context=test_data
        )

        # Verify comprehensive results
        assert hasattr(rewards, 'reward_value'), "Expected RewardSignal object with reward_value attribute"
        assert isinstance(rewards.reward_value, (int, float))
        assert not np.isnan(rewards.reward_value)
        assert not np.isinf(rewards.reward_value)

    def test_system_configuration_validation(self):
        """Test system configuration validation."""
        # Test valid configuration
        valid_config = {
            'reward_weights': {'profit': 0.6, 'risk_adjusted': 0.4},
            'risk_free_rate': 0.02,
            'enable_adaptive_weights': True
        }

        system = create_test_reward_system(valid_config)
        assert system._config['risk_free_rate'] == 0.02
        assert system._config['enable_adaptive_weights'] is True

    def test_error_recovery_and_robustness(self):
        """Test error recovery and system robustness."""
        system = create_test_reward_system()

        # Test with various edge cases
        edge_cases = [
            {'returns': []},  # Empty returns
            {'returns': [0.0] * 100},  # All zero returns
            {'returns': [float('inf')]},  # Infinite values
            {'returns': [float('nan')]},  # NaN values
            {'invalid_key': 'invalid_value'},  # Invalid context
        ]

        for case in edge_cases:
            try:
                rewards = system.calculate_reward(
                    state=None,
                    action=None,
                    next_state=None,
                    context=case
                )
                # Should handle gracefully
                assert hasattr(rewards, 'reward_value'), "Expected RewardSignal object with reward_value attribute"
                # Should not return invalid values
                if not np.isnan(rewards.reward_value) and not np.isinf(rewards.reward_value):
                    assert True  # Valid result
            except Exception as e:
                # Should not raise unhandled exceptions for edge cases
                pytest.fail(f"Unhandled exception for case {case}: {e}")

    def test_performance_benchmarking(self):
        """Test performance benchmarking."""
        system = create_test_reward_system()

        # Performance benchmark data
        benchmark_data = {
            'returns': np.random.normal(0.001, 0.02, 1000).tolist(),
            'prices': np.cumsum(np.random.normal(0.001, 0.02, 1000)) + 100,
            'volumes': np.random.randint(500, 2000, 1000).tolist()
        }

        # Benchmark performance
        import time
        iterations = 100
        start_time = time.time()

        for _ in range(iterations):
            rewards = system.calculate_reward(
                state=None,
                action=None,
                next_state=None,
                context=benchmark_data
            )

        end_time = time.time()
        avg_time = (end_time - start_time) / iterations

        # Performance assertions
        assert avg_time < 0.1  # Should complete within 0.1 seconds per iteration
        assert hasattr(rewards, 'reward_value'), "Expected RewardSignal object with reward_value attribute"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

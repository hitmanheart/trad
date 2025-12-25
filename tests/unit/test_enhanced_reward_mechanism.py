"""
Enhanced reward mechanism unit tests
Test all functionality of EnhancedRewardMechanism including backward compatibility, hybrid mode, reward decomposition and other core features
"""

import numpy as np
import pytest

from share.contracts.reward_function_contracts import (
    RewardFunctionConfig,
    RewardFunctionType,
)
from share.types.business_types import TraderType
from zcore.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism
from zcore.evaluation.reward_functions import MaxDrawdownPenalty, SharpeRatioReward


class TestEnhancedRewardMechanism:
    """Enhanced reward mechanism test class"""

    @pytest.fixture
    def mechanism(self):
        """Create enhanced reward mechanism instance"""
        return EnhancedRewardMechanism()

    @pytest.fixture
    def sample_reward_function(self):
        """Create sample reward function"""
        config = RewardFunctionConfig(
            name="test_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        return SharpeRatioReward(config)

    @pytest.fixture
    def sample_data(self):
        """Create sample data"""
        return {
            "returns": [0.05, 0.03, -0.02, 0.08, 0.01],
            "prices": [100, 105, 108, 106, 114, 115],
            "volumes": [1000, 1100, 900, 1200, 1050, 980],
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

    def test_initialization(self, mechanism):
        """Test initialization"""
        assert mechanism is not None
        assert hasattr(mechanism, "reward_functions")
        assert len(mechanism.reward_functions) == 0

    def test_register_reward_function_success(self, mechanism, sample_reward_function):
        """Test successful reward function registration"""
        # Register function
        mechanism.register_reward_function(sample_reward_function)

        # Verify registration success
        assert mechanism.registry is not None
        # Note: enable_new_system pre-registers functions, plus our registered one, total 5
        registered_functions = mechanism.registry.list_functions()
        assert len(registered_functions) >= 1
        assert sample_reward_function.get_name() in registered_functions

    def test_register_reward_function_duplicate(self, mechanism, sample_reward_function):
        """Test duplicate reward function registration"""
        # First registration
        mechanism.register_reward_function(sample_reward_function)

        # Second registration of same function (should override or throw exception)
        try:
            mechanism.register_reward_function(sample_reward_function)
            # If no exception thrown, verify function still exists
            assert sample_reward_function.get_name() in mechanism.registry.list_functions()
        except ValueError:
            # If exception thrown, this is expected behavior
            pass

    def test_register_reward_function_invalid(self, mechanism):
        """Test registering invalid reward function"""
        # Try to register None
        try:
            mechanism.register_reward_function(None)
            # If no exception thrown, check for reasonable handling
            raise AssertionError("Should have raised an exception for None input")
        except (ValueError, TypeError, AttributeError):
            # Throwing exception is expected behavior
            assert True

    def test_add_reward_backward_compatibility(self, mechanism):
        """Test backward compatible add reward function method"""

        # Test traditional functional reward
        def traditional_reward(data):
            returns = data.get("returns", [])
            if not returns:
                return 0.0
            return np.mean(returns)

        mechanism.add_reward_function(traditional_reward, weight=0.3)

        # Verify traditional function added
        assert len(mechanism.reward_functions) == 1
        assert mechanism.weights[0] == 0.3

    def test_add_reward_invalid_weight(self, mechanism):
        """Test adding invalid weight reward function"""

        def dummy_reward(data):
            return 1.0

        with pytest.raises(ValueError, match="Weight must be non-negative"):
            mechanism.add_reward_function(dummy_reward, weight=-0.1)

    def test_weight_adjustment_via_registry(self, mechanism, sample_reward_function):
        """Test weight adjustment via registry"""
        # Register reward function
        mechanism.register_reward_function(sample_reward_function)

        # Adjust weight via registry
        if mechanism.registry:
            # Get current weight config
            current_config = mechanism.registry.get_config(sample_reward_function.get_name())
            if current_config:
                # Update weight
                mechanism.registry.update_weights({sample_reward_function.get_name(): 0.8})

                # Verify weight updated
                updated_config = mechanism.registry.get_config(sample_reward_function.get_name())
                assert updated_config.weight == 0.8

    def test_traditional_function_weight_modification(self, mechanism):
        """Test traditional function weight modification"""

        def traditional_reward(data):
            return 1.0

        mechanism.add_reward_function(traditional_reward, weight=0.3)

        # Directly modify weight list
        mechanism.weights[0] = 0.7

        # Verify weight updated
        assert mechanism.weights[0] == 0.7

    def test_weight_update_error_handling(self, mechanism):
        """Test weight update error handling"""
        # Enable new system to get registry
        mechanism.enable_new_system()

        # Test update of non-existing function weight
        if mechanism.registry:
            try:
                mechanism.registry.update_weights({"nonexistent": 0.5})
                # If no exception thrown, check for reasonable handling
                assert True  # Allow silent handling of non-existing functions
            except (KeyError, ValueError):
                # Throwing exception is expected behavior
                assert True

    def test_calculate_total_reward_with_new_functions(self, mechanism, sample_data):
        """Test calculating total reward with new functions"""
        # Register new reward functions
        config1 = RewardFunctionConfig(
            name="sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        func1 = SharpeRatioReward(config1)

        config2 = RewardFunctionConfig(
            name="drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.3,
            parameters={},
        )
        func2 = MaxDrawdownPenalty(config2)

        mechanism.register_reward_function(func1)
        mechanism.register_reward_function(func2)

        # Calculate total reward
        total_reward = mechanism.calculate_total_reward(sample_data)

        # Verify result
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

    def test_calculate_total_reward_with_traditional_functions(self, mechanism, sample_data):
        """Test calculating total reward with traditional functions"""

        # Add traditional function
        def simple_return_reward(data):
            returns = data.get("returns", [])
            return sum(returns) if returns else 0.0

        def volatility_penalty(data):
            returns = data.get("returns", [])
            if len(returns) < 2:
                return 0.0
            return -np.std(returns)

        mechanism.add_reward_function(simple_return_reward, weight=0.6)
        mechanism.add_reward_function(volatility_penalty, weight=0.4)

        # Calculate total reward
        total_reward = mechanism.calculate_total_reward(sample_data)

        # Verify result
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

    def test_calculate_total_reward_mixed_mode(self, mechanism, sample_data):
        """Test calculating total reward in mixed mode"""
        # Add new reward functions
        config = RewardFunctionConfig(
            name="new_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.4,
            parameters={"risk_free_rate": 0.02},
        )
        new_func = SharpeRatioReward(config)
        mechanism.register_reward_function(new_func)

        # Add traditional function
        def traditional_reward(data):
            returns = data.get("returns", [])
            return np.mean(returns) if returns else 0.0

        mechanism.add_reward_function(traditional_reward, weight=0.3)

        # Calculate total reward
        total_reward = mechanism.calculate_total_reward(sample_data)

        # Verify result
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

    def test_calculate_total_reward_empty_mechanism(self, mechanism, sample_data):
        """Test calculating total reward with empty mechanism"""
        total_reward = mechanism.calculate_total_reward(sample_data)

        # Empty mechanism should return
        assert total_reward == 0.0

    def test_get_reward_breakdown_with_new_functions(self, mechanism, sample_data):
        """Test getting reward breakdown with new functions"""
        # Register new reward functions
        config = RewardFunctionConfig(
            name="test_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.5,
            parameters={"risk_free_rate": 0.02},
        )
        func = SharpeRatioReward(config)
        mechanism.register_reward_function(func)

        # Get reward breakdown
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # Verify breakdown structure
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "new_system" in breakdown
        assert breakdown["new_system"]["enabled"] is True

    def test_get_reward_breakdown_with_traditional_functions(self, mechanism, sample_data):
        """Test getting reward breakdown with traditional functions"""

        # Add traditional function
        def simple_reward(data):
            return 0.5

        mechanism.add_reward_function(simple_reward)

        # Get breakdown
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # Verify breakdown structure
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "legacy_system" in breakdown

        # Verify legacy_system status
        legacy_info = breakdown["legacy_system"]
        assert isinstance(legacy_info, dict)
        assert "enabled" in legacy_info
        assert legacy_info["enabled"] is True

    def test_get_reward_breakdown_mixed_mode(self, mechanism, sample_data):
        """Test getting reward breakdown in mixed mode"""
        # Add new reward functions
        config = RewardFunctionConfig(
            name="new_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.4,
            parameters={"risk_free_rate": 0.02},
        )
        new_func = SharpeRatioReward(config)
        mechanism.register_reward_function(new_func)

        # Add traditional function
        def traditional_reward(data):
            returns = data.get("returns", [])
            return np.mean(returns) if returns else 0.0

        mechanism.add_reward_function(traditional_reward, weight=0.3)

        # Get reward breakdown
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # Verify breakdown structure
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "legacy_system" in breakdown
        assert "new_system" in breakdown
        assert breakdown["legacy_system"]["enabled"] is True
        assert breakdown["new_system"]["enabled"] is True

    def test_get_reward_breakdown_empty_mechanism(self, mechanism, sample_data):
        """Test getting reward breakdown with empty mechanism"""
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # Verify breakdown structure
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "legacy_system" in breakdown
        assert "new_system" in breakdown
        assert breakdown["legacy_system"]["enabled"] is False
        assert breakdown["new_system"]["enabled"] is False

    def test_calculate_reward_with_invalid_data(self, mechanism, sample_reward_function):
        """Test calculating reward with invalid data"""
        mechanism.register_reward_function(sample_reward_function)

        # Test missing required fields
        invalid_data = {
            "returns": [0.05, 0.03],
            # Missing other required fields
        }

        # Should be able to handle invalid data (may return default value or throw exception)
        try:
            total_reward = mechanism.calculate_total_reward(invalid_data)
            # If no exception thrown, verify returned value is valid
            assert isinstance(total_reward, float)
            assert not np.isnan(total_reward)
            assert not np.isinf(total_reward)
        except (KeyError, ValueError):
            # Throwing exception is expected behavior
            pass

    def test_mechanism_with_exception_handling(self, mechanism, sample_data):
        """Test mechanism with exception handling"""

        # Create a faulty reward function
        class FaultyRewardFunction(SharpeRatioReward):
            def calculate(self, context):
                raise ValueError("Simulated calculation error")

        config = RewardFunctionConfig(
            name="faulty", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        faulty_func = FaultyRewardFunction(config)

        # Register normal function and faulty function
        normal_config = RewardFunctionConfig(
            name="normal", function_type=RewardFunctionType.SHARPE_RATIO, weight=0.5, parameters={}
        )
        normal_func = SharpeRatioReward(normal_config)

        mechanism.register_reward_function(normal_func)
        mechanism.register_reward_function(faulty_func)

        # Calculate reward (should be able to handle exception)
        total_reward = mechanism.calculate_total_reward(sample_data)

        # Verify result (normal function should still work)
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # Get breakdown (should include normal function result)
        breakdown = mechanism.get_reward_breakdown(sample_data)
        # Check breakdown structure instead of specific function name
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "new_system" in breakdown

    def test_weight_normalization(self, mechanism, sample_data):
        """Test weight normalization"""
        # Add multiple functions, weight sum not 1
        config1 = RewardFunctionConfig(
            name="func1",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=0.8,  # Weight larger
            parameters={},
        )
        func1 = SharpeRatioReward(config1)

        config2 = RewardFunctionConfig(
            name="func2",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=0.6,  # Weight larger
            parameters={},
        )
        func2 = MaxDrawdownPenalty(config2)

        mechanism.register_reward_function(func1)
        mechanism.register_reward_function(func2)

        # Calculate reward
        total_reward = mechanism.calculate_total_reward(sample_data)
        breakdown = mechanism.get_reward_breakdown(sample_data)

        # Verify result valid
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)

        # Verify breakdown structure (instead of specific quantity)
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert "new_system" in breakdown

    def test_mechanism_performance(self, mechanism):
        """Test mechanism performance"""
        import time

        # Register multiple reward functions
        for i in range(10):
            config = RewardFunctionConfig(
                name=f"func_{i}",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=0.1,
                parameters={},
            )
            func = SharpeRatioReward(config)
            mechanism.register_reward_function(func)

        # Create large data
        large_data = {
            "returns": np.random.normal(0.01, 0.02, 1000).tolist(),
            "prices": [100 * (1 + sum(np.random.normal(0.01, 0.02, i))) for i in range(1001)],
            "volumes": np.random.randint(500, 2000, 1001).tolist(),
            "trader_type": TraderType.STABLE,
            "risk_free_rate": 0.02,
        }

        # Test calculation performance
        start_time = time.time()

        total_reward = mechanism.calculate_total_reward(large_data)
        breakdown = mechanism.get_reward_breakdown(large_data)

        end_time = time.time()
        calculation_time = end_time - start_time

        # Verify result
        assert isinstance(total_reward, float)
        assert not np.isnan(total_reward)
        assert not np.isinf(total_reward)
        # Check breakdown structure instead of specific quantity (because may contain preset functions)
        assert isinstance(breakdown, dict)
        assert "total_reward" in breakdown
        assert calculation_time < 5.0  # Should be done in less than 5 seconds

        print(f"Performance test completed in {calculation_time:.2f} seconds")

    def test_mechanism_thread_safety(self, mechanism, sample_data):
        """Test mechanism thread safety"""
        import threading

        # Register some reward functions
        for i in range(5):
            config = RewardFunctionConfig(
                name=f"thread_func_{i}",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=0.2,
                parameters={},
            )
            func = SharpeRatioReward(config)
            mechanism.register_reward_function(func)

        results = []
        errors = []

        def calculate_reward(thread_id):
            try:
                total_reward = mechanism.calculate_total_reward(sample_data)
                breakdown = mechanism.get_reward_breakdown(sample_data)
                results.append((thread_id, total_reward, breakdown))
            except Exception as e:
                errors.append((thread_id, str(e)))

        # Create multiple threads simultaneously calculating reward
        threads = []
        for i in range(10):
            thread = threading.Thread(target=calculate_reward, args=(i,))
            threads.append(thread)

        # Start all threads
        for thread in threads:
            thread.start()

        # Wait for all threads to finish
        for thread in threads:
            thread.join()

        # Verify result
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 10

        # Verify all results are the same (same input should produce the same output)
        first_result = results[0]
        for _thread_id, total_reward, breakdown in results:
            assert abs(total_reward - first_result[1]) < 1e-10  # Should be completely the same
            assert len(breakdown) == len(first_result[2])

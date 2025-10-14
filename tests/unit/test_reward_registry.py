#!/usr/bin/env python3
"""Reward registry tests."""


import pytest
from zcore.rewards.reward_registry import (
    RewardRegistry,
    get_reward_function,
    list_registered_functions,
    register_reward_function,
)


class TestRewardRegistryBasic:
    """Test basic reward registry functionality."""

    def test_register_and_get_function(self):
        """Test register and get reward function."""
        # Create a test reward function
        def test_reward(returns):
            return sum(returns) / len(returns) if returns else 0.0

        # Register the function
        RewardRegistry.register('test_reward', test_reward)

        # Get the function back
        retrieved_func = RewardRegistry.get('test_reward')

        # Verify function retrieval
        assert retrieved_func is test_reward

        # Test function execution
        test_data = [0.01, -0.02, 0.03]
        result = retrieved_func(test_data)
        expected = sum(test_data) / len(test_data)
        assert result == expected

    def test_register_duplicate_function(self):
        """Test register duplicate function."""
        def func1(data):
            return 1.0

        def func2(data):
            return 2.0

        # Register first function
        RewardRegistry.register('duplicate_test', func1)

        # Try to register duplicate
        with pytest.raises(ValueError):
            RewardRegistry.register('duplicate_test', func2)

        # Verify original function is still there
        retrieved = RewardRegistry.get('duplicate_test')
        assert retrieved is func1

    def test_get_nonexistent_function(self):
        """Test get nonexistent function."""
        with pytest.raises(KeyError):
            RewardRegistry.get('nonexistent_function')

    def test_list_empty_registry(self):
        """Test list functions from empty registry."""
        # Clear registry for test
        RewardRegistry._registry.clear()

        functions = RewardRegistry.list()
        assert functions == []

    def test_list_functions(self):
        """Test list registered functions."""
        # Clear registry first
        RewardRegistry._registry.clear()

        # Register multiple functions
        def func1(data): return 1.0
        def func2(data): return 2.0
        def func3(data): return 3.0

        RewardRegistry.register('func1', func1)
        RewardRegistry.register('func2', func2)
        RewardRegistry.register('func3', func3)

        # List functions
        functions = RewardRegistry.list()

        # Verify list contains all registered functions
        assert len(functions) == 3
        assert 'func1' in functions
        assert 'func2' in functions
        assert 'func3' in functions


class TestRewardRegistryAdvanced:
    """Test advanced reward registry functionality."""

    def test_register_with_metadata(self):
        """Test register function with metadata."""
        def complex_reward(data):
            return len(data)

        metadata = {
            'description': 'Complex reward function',
            'author': 'Test Author',
            'version': '1.0.0',
            'parameters': {
                'data_type': 'list',
                'return_type': 'float'
            }
        }

        # Register with metadata
        RewardRegistry.register('complex_reward', complex_reward, metadata=metadata)

        # Get function with metadata
        func, meta = RewardRegistry.get_with_metadata('complex_reward')

        # Verify function and metadata
        assert func is complex_reward
        assert meta == metadata

        # Test function execution
        test_data = [1, 2, 3, 4, 5]
        result = func(test_data)
        assert result == 5

    def test_get_metadata_only(self):
        """Test get metadata only."""
        def test_func(data):
            return 0.0

        metadata = {'description': 'Test function'}
        RewardRegistry.register('metadata_test', test_func, metadata=metadata)

        # Get metadata only
        retrieved_metadata = RewardRegistry.get_metadata('metadata_test')
        assert retrieved_metadata == metadata

    def test_get_metadata_nonexistent(self):
        """Test get metadata for nonexistent function."""
        with pytest.raises(KeyError):
            RewardRegistry.get_metadata('nonexistent')

    def test_update_metadata(self):
        """Test update function metadata."""
        def updatable_func(data):
            return 1.0

        initial_metadata = {'version': '1.0.0', 'author': 'Original'}
        RewardRegistry.register('updatable', updatable_func, metadata=initial_metadata)

        # Update metadata
        new_metadata = {'version': '2.0.0', 'author': 'Updated', 'new_field': 'value'}
        RewardRegistry.update_metadata('updatable', new_metadata)

        # Verify metadata update
        retrieved_metadata = RewardRegistry.get_metadata('updatable')
        assert retrieved_metadata == new_metadata

        # Function should still work
        func = RewardRegistry.get('updatable')
        assert func([1, 2, 3]) == 1.0

    def test_update_nonexistent_metadata(self):
        """Test update metadata for nonexistent function."""
        with pytest.raises(KeyError):
            RewardRegistry.update_metadata('nonexistent', {'test': 'value'})


class TestRewardRegistryEdgeCases:
    """Test reward registry edge cases."""

    def test_register_invalid_function(self):
        """Test register invalid function."""
        # Test registering non-callable
        with pytest.raises(TypeError):
            RewardRegistry.register('invalid', 'not_a_function')

        # Test registering None
        with pytest.raises(TypeError):
            RewardRegistry.register('none_func', None)

    def test_register_empty_name(self):
        """Test register function with empty name."""
        def valid_func(data):
            return 0.0

        with pytest.raises(ValueError):
            RewardRegistry.register('', valid_func)

        with pytest.raises(ValueError):
            RewardRegistry.register(None, valid_func)

    def test_register_with_invalid_metadata(self):
        """Test register with invalid metadata."""
        def func(data): return 0.0

        # Test with non-dict metadata
        with pytest.raises(TypeError):
            RewardRegistry.register('invalid_meta', func, metadata='not_a_dict')

    def test_unregister_function(self):
        """Test unregister function."""
        def to_remove(data):
            return 999.0

        # Register then unregister
        RewardRegistry.register('removable', to_remove)
        assert 'removable' in RewardRegistry.list()

        RewardRegistry.unregister('removable')
        assert 'removable' not in RewardRegistry.list()

        # Verify function is gone
        with pytest.raises(KeyError):
            RewardRegistry.get('removable')

    def test_unregister_nonexistent(self):
        """Test unregister nonexistent function."""
        with pytest.raises(KeyError):
            RewardRegistry.unregister('nonexistent')

    def test_clear_registry(self):
        """Test clear entire registry."""
        # Add some functions
        def func1(data): return 1.0
        def func2(data): return 2.0

        RewardRegistry.register('func1', func1)
        RewardRegistry.register('func2', func2)

        # Verify functions are there
        assert len(RewardRegistry.list()) == 2

        # Clear registry
        RewardRegistry.clear()

        # Verify registry is empty
        assert RewardRegistry.list() == []

    def test_registry_persistence(self):
        """Test registry persistence across instances."""
        # Registry should be singleton-like
        instance1 = RewardRegistry
        instance2 = RewardRegistry

        def test_func(data):
            return 42.0

        # Register via first instance
        instance1.register('persistence_test', test_func)

        # Should be accessible via second instance
        func_from_instance2 = instance2.get('persistence_test')
        assert func_from_instance2 is test_func

        # List should be the same
        assert instance1.list() == instance2.list()


class TestRewardRegistryValidation:
    """Test reward registry validation."""

    def test_validate_function_signature_valid(self):
        """Test validate valid function signature."""
        def valid_func(data):
            return sum(data)

        # Should not raise exception
        RewardRegistry._validate_function_signature(valid_func)

    def test_validate_function_signature_invalid(self):
        """Test validate invalid function signature."""
        # Function with no parameters
        def no_params():
            return 0.0

        with pytest.raises(ValueError):
            RewardRegistry._validate_function_signature(no_params)

        # Function with wrong parameter name
        def wrong_param_name(x):
            return x

        with pytest.raises(ValueError):
            RewardRegistry._validate_function_signature(wrong_param_name)

    def test_validate_metadata_valid(self):
        """Test validate valid metadata."""
        valid_metadata = {
            'description': 'Test function',
            'author': 'Test Author',
            'version': '1.0.0'
        }

        # Should not raise exception
        RewardRegistry._validate_metadata(valid_metadata)

    def test_validate_metadata_invalid(self):
        """Test validate invalid metadata."""
        # Non-dict metadata
        with pytest.raises(TypeError):
            RewardRegistry._validate_metadata('invalid')

        # Dict with non-string keys
        invalid_metadata = {1: 'value', 2: 'value2'}
        with pytest.raises(TypeError):
            RewardRegistry._validate_metadata(invalid_metadata)

        # Dict with non-serializable values
        invalid_metadata = {'key': object()}  # Not serializable
        with pytest.raises(TypeError):
            RewardRegistry._validate_metadata(invalid_metadata)


class TestConvenienceFunctions:
    """Test convenience functions."""

    def test_register_reward_function_decorator(self):
        """Test register reward function decorator."""
        @register_reward_function('decorator_test')
        def decorated_func(data):
            return len(data) * 2.0

        # Function should be registered
        retrieved_func = get_reward_function('decorator_test')
        assert retrieved_func is decorated_func

        # Test function execution
        test_data = [1, 2, 3]
        result = retrieved_func(test_data)
        assert result == 6.0

    def test_register_reward_function_with_metadata(self):
        """Test register with metadata using decorator."""
        metadata = {'description': 'Decorated function', 'version': '1.0'}

        @register_reward_function('meta_decorator', metadata=metadata)
        def meta_func(data):
            return sum(data)

        # Verify registration with metadata
        func, retrieved_metadata = RewardRegistry.get_with_metadata('meta_decorator')
        assert func is meta_func
        assert retrieved_metadata == metadata

    def test_get_reward_function_convenience(self):
        """Test get reward function convenience."""
        def convenience_func(data):
            return data[0] if data else 0.0

        RewardRegistry.register('convenience_test', convenience_func)

        # Use convenience function
        retrieved = get_reward_function('convenience_test')
        assert retrieved is convenience_func

    def test_list_registered_functions_convenience(self):
        """Test list registered functions convenience."""
        # Clear registry first
        RewardRegistry.clear()

        # Register some functions
        def func1(data): return 1.0
        def func2(data): return 2.0

        RewardRegistry.register('func1', func1)
        RewardRegistry.register('func2', func2)

        # Use convenience function
        functions = list_registered_functions()

        # Verify list
        assert len(functions) == 2
        assert 'func1' in functions
        assert 'func2' in functions

    def test_get_reward_function_nonexistent(self):
        """Test get nonexistent function with convenience function."""
        with pytest.raises(KeyError):
            get_reward_function('nonexistent_convenience')


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

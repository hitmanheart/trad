#!/usr/bin/env python3
"""
Test cache compatibility adapter
===============================

Test cache compatibility adapter functionality for backward compatibility
"""

from unittest.mock import Mock

import pytest

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter


class TestCacheCompatibilityAdapter:
    """Test CacheCompatibilityAdapter class"""

    def setup_method(self):
        """Test setup"""
        self.mock_cache_manager = Mock()
        self.adapter = CacheCompatibilityAdapter(self.mock_cache_manager)

    def test_init(self):
        """Test initialization"""
        assert self.adapter._cache_manager is self.mock_cache_manager

    def test_setitem_getitem(self):
        """Test setting and getting items"""
        # Set mock return value
        self.mock_cache_manager.get.return_value = "test_value"

        # Test setting
        self.adapter["test_key"] = "test_value"
        self.mock_cache_manager.set.assert_called_once_with("test_key", "test_value")

        # Test getting
        result = self.adapter["test_key"]
        self.mock_cache_manager.get.assert_called_once_with("test_key")
        assert result == "test_value"

    def test_delitem(self):
        """Test deleting items"""
        self.adapter.delete("test_key")
        self.mock_cache_manager.delete.assert_called_once_with("test_key")

    def test_contains(self):
        """Test contains operation"""
        self.mock_cache_manager.exists.return_value = True

        result = "test_key" in self.adapter
        self.mock_cache_manager.exists.assert_called_once_with("test_key")
        assert result is True

    def test_len(self):
        """Test length operation"""
        self.mock_cache_manager.size.return_value = 5

        result = len(self.adapter)
        self.mock_cache_manager.size.assert_called_once()
        assert result == 5

    def test_clear(self):
        """Test clear operation"""
        self.adapter.clear()
        self.mock_cache_manager.clear.assert_called_once()

    def test_keys(self):
        """Test keys operation"""
        expected_keys = ["key1", "key2", "key3"]
        self.mock_cache_manager.keys.return_value = expected_keys

        result = self.adapter.keys()
        self.mock_cache_manager.keys.assert_called_once()
        assert result == expected_keys

    def test_values(self):
        """Test values operation"""
        expected_values = ["value1", "value2", "value3"]
        self.mock_cache_manager.values.return_value = expected_values

        result = self.adapter.values()
        self.mock_cache_manager.values.assert_called_once()
        assert result == expected_values

    def test_items(self):
        """Test items operation"""
        expected_items = [("key1", "value1"), ("key2", "value2")]
        self.mock_cache_manager.items.return_value = expected_items

        result = self.adapter.items()
        self.mock_cache_manager.items.assert_called_once()
        assert result == expected_items

    def test_get_with_default(self):
        """Test get with default value"""
        self.mock_cache_manager.get.return_value = None

        result = self.adapter.get("nonexistent_key", "default_value")
        self.mock_cache_manager.get.assert_called_once_with("nonexistent_key")
        assert result == "default_value"

    def test_pop(self):
        """Test pop operation"""
        self.mock_cache_manager.get.return_value = "popped_value"

        result = self.adapter.pop("test_key")
        self.mock_cache_manager.get.assert_called_once_with("test_key")
        self.mock_cache_manager.delete.assert_called_once_with("test_key")
        assert result == "popped_value"

    def test_pop_with_default(self):
        """Test pop with default value"""
        self.mock_cache_manager.get.return_value = None

        result = self.adapter.pop("nonexistent_key", "default_value")
        self.mock_cache_manager.get.assert_called_once_with("nonexistent_key")
        assert result == "default_value"

    def test_update(self):
        """Test update operation"""
        update_dict = {"key1": "value1", "key2": "value2"}

        self.adapter.update(update_dict)

        # Verify all items were set
        expected_calls = [
            (("key1", "value1"),),
            (("key2", "value2"),)
        ]
        actual_calls = self.mock_cache_manager.set.call_args_list
        assert len(actual_calls) == 2
        for call in actual_calls:
            assert call in expected_calls

    def test_setdefault(self):
        """Test setdefault operation"""
        # Test when key doesn't exist
        self.mock_cache_manager.exists.return_value = False

        result = self.adapter.setdefault("new_key", "default_value")

        self.mock_cache_manager.exists.assert_called_once_with("new_key")
        self.mock_cache_manager.set.assert_called_once_with("new_key", "default_value")
        assert result == "default_value"

    def test_setdefault_existing_key(self):
        """Test setdefault with existing key"""
        # Test when key exists
        self.mock_cache_manager.exists.return_value = True
        self.mock_cache_manager.get.return_value = "existing_value"

        result = self.adapter.setdefault("existing_key", "default_value")

        self.mock_cache_manager.exists.assert_called_once_with("existing_key")
        self.mock_cache_manager.get.assert_called_once_with("existing_key")
        # set should not be called for existing key
        self.mock_cache_manager.set.assert_not_called()
        assert result == "existing_value"

    def test_iter(self):
        """Test iterator operation"""
        expected_keys = ["key1", "key2", "key3"]
        self.mock_cache_manager.keys.return_value = expected_keys

        result = list(iter(self.adapter))
        self.mock_cache_manager.keys.assert_called_once()
        assert result == expected_keys

    def test_repr(self):
        """Test string representation"""
        expected_items = [("key1", "value1"), ("key2", "value2")]
        self.mock_cache_manager.items.return_value = expected_items

        result = repr(self.adapter)
        expected_repr = f"CacheCompatibilityAdapter({dict(expected_items)})"
        assert result == expected_repr

    def test_error_handling(self):
        """Test error handling"""
        # Test when cache manager raises exception
        self.mock_cache_manager.get.side_effect = Exception("Cache error")

        with pytest.raises(Exception, match="Cache error"):
            _ = self.adapter["test_key"]

    def test_none_values(self):
        """Test handling of None values"""
        self.mock_cache_manager.get.return_value = None

        # Setting None should work
        self.adapter["test_key"] = None
        self.mock_cache_manager.set.assert_called_once_with("test_key", None)

        # Getting None should work
        result = self.adapter["test_key"]
        assert result is None

    def test_complex_data_types(self):
        """Test handling of complex data types"""
        complex_data = {
            "list": [1, 2, 3],
            "dict": {"nested": "value"},
            "tuple": (1, 2, 3)
        }

        self.mock_cache_manager.get.return_value = complex_data

        self.adapter["complex_key"] = complex_data
        self.mock_cache_manager.set.assert_called_once_with("complex_key", complex_data)

        result = self.adapter["complex_key"]
        assert result == complex_data

    def test_cache_manager_interface_compatibility(self):
        """Test compatibility with different cache manager interfaces"""
        # Test with minimal interface
        minimal_cache = Mock()
        minimal_cache.get.return_value = "value"

        adapter = CacheCompatibilityAdapter(minimal_cache)

        # Basic operations should work
        adapter["key"] = "value"
        result = adapter["key"]

        minimal_cache.set.assert_called_once_with("key", "value")
        minimal_cache.get.assert_called_once_with("key")
        assert result == "value"

    def test_set_signature_fallback_is_counted(self):
        """当底层仅支持 set(key,value,ttl) 时，应走 fallback 且可观测计数。"""

        class UnifiedOnlyCache:
            def __init__(self):
                self.calls = []

            def set(self, key, value, ttl):  # noqa: ANN001
                self.calls.append((key, value, ttl))
                return True

        cache = UnifiedOnlyCache()
        adapter = CacheCompatibilityAdapter(cache)

        assert adapter._compat_stats["legacy_set_signature_fallback"] == 0
        assert adapter.set("k", "v") is True
        assert adapter._compat_stats["legacy_set_signature_fallback"] == 1
        assert cache.calls == [("k", "v", None)]


class TestCacheCompatibilityAdapterIntegration:
    """Integration tests for CacheCompatibilityAdapter"""

    def test_with_unified_cache_manager(self):
        """Test integration with unified cache manager"""
        try:
            from zinfra.interfaces.i_cache_manager import CacheStrategy
            from zinfra.persistence.cache_strategy_manager import CacheStrategyManager

            strategy_manager = CacheStrategyManager()
            cache_manager = strategy_manager.get_cache_manager(CacheStrategy.MEMORY)
            adapter = CacheCompatibilityAdapter(cache_manager)

            # Test basic operations
            adapter["test_key"] = "test_value"
            assert adapter["test_key"] == "test_value"
            assert "test_key" in adapter

            del adapter["test_key"]
            assert "test_key" not in adapter

        except ImportError:
            pytest.skip("Unified cache system not available")

    def test_with_redis_unified_cache(self):
        """Test integration with Redis unified cache"""
        try:
            from zinfra.interfaces.i_cache_manager import CacheStrategy
            from zinfra.persistence.cache_strategy_manager import CacheStrategyManager

            strategy_manager = CacheStrategyManager()
            cache_manager = strategy_manager.get_cache_manager(CacheStrategy.REDIS)
            adapter = CacheCompatibilityAdapter(cache_manager)

            # Test that adapter can be created
            assert adapter._cache_manager is cache_manager

        except ImportError:
            pytest.skip("Unified cache system not available")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

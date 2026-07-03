"""ICacheManager interface tests

Test cache management interface definition and contract validation.
"""

from abc import ABC
from datetime import timedelta
from typing import Any, TypeAlias

import pytest

from share.interfaces.i_cache_manager import CacheStats, ICacheManager

CacheValue: TypeAlias = object
CacheTtl: TypeAlias = int | timedelta | None


class TestICacheManagerInterface:
    """Test ICacheManager interface definition"""

    def test_interface_is_abstract(self) -> None:
        """Test interface is abstract class"""
        assert issubclass(ICacheManager, ABC)

        # Verify cannot instantiate directly
        with pytest.raises(TypeError):
            ICacheManager.__call__()

    def test_interface_has_required_methods(self) -> None:
        """Test interface contains required abstract methods"""
        required_methods = [
            "get",
            "set",
            "delete",
            "exists",
            "clear",
            "get_many",
            "set_many",
            "delete_many",
            "get_ttl",
            "set_ttl",
            "get_stats",
            "get_size",
            "health_check",
            "clear_pattern",
            "get_keys",
        ]

        for method_name in required_methods:
            assert hasattr(ICacheManager, method_name)
            method = getattr(ICacheManager, method_name)
            assert getattr(method, "__isabstractmethod__", False), (
                f"{method_name} should be abstract"
            )

    def test_cache_stats_dataclass(self) -> None:
        """Test CacheStats dataclass"""
        stats = CacheStats()

        # Verify default values
        assert stats.hits == 0
        assert stats.misses == 0
        assert stats.hit_rate == 0.0
        assert stats.total_keys == 0
        assert stats.memory_usage == 0
        assert stats.evictions == 0

        # Verify can set values
        stats = CacheStats(hits=10, misses=5, hit_rate=0.67)
        assert stats.hits == 10
        assert stats.misses == 5
        assert stats.hit_rate == 0.67


class MockCacheManager(ICacheManager):
    """Mock implementation of ICacheManager for testing"""

    def __init__(self) -> None:
        self._cache: dict[str, CacheValue] = {}
        self._stats = CacheStats()
        self._ttls: dict[str, int | timedelta] = {}  # Store TTL information

    def get(self, key: str, default: CacheValue = None) -> CacheValue:
        if key in self._cache:
            self._stats.hits += 1
            return self._cache[key]
        self._stats.misses += 1
        return default

    def set(self, key: str, value: CacheValue, ttl: CacheTtl = None) -> bool:
        self._cache[key] = value
        if ttl is not None:
            self._ttls[key] = ttl
        self._stats.total_keys = len(self._cache)
        return True

    def delete(self, key: str) -> bool:
        if key in self._cache:
            del self._cache[key]
            if key in self._ttls:
                del self._ttls[key]
            self._stats.total_keys = len(self._cache)
            return True
        return False

    def exists(self, key: str) -> bool:
        return key in self._cache

    def clear(self, pattern: str | None = None) -> int:
        if pattern is None:
            count = len(self._cache)
            self._cache.clear()
            self._ttls.clear()
            self._stats.total_keys = 0
            self._stats.evictions += count
            return count
        # Simple pattern matching
        import fnmatch

        keys_to_delete = [k for k in self._cache if fnmatch.fnmatch(k, pattern)]
        for key in keys_to_delete:
            self.delete(key)
        return len(keys_to_delete)

    def get_many(self, keys: list[str]) -> dict[str, CacheValue]:
        return {key: self.get(key) for key in keys}

    def set_many(self, mapping: dict[str, CacheValue], ttl: CacheTtl = None) -> bool:
        for key, value in mapping.items():
            self.set(key, value, ttl)
        return True

    def delete_many(self, keys: list[str]) -> int:
        deleted = 0
        for key in keys:
            if self.delete(key):
                deleted += 1
        return deleted

    def get_ttl(self, key: str) -> int | None:
        if key not in self._cache:
            return None
        ttl = self._ttls.get(key, -1)
        return int(ttl.total_seconds()) if isinstance(ttl, timedelta) else int(ttl)

    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        if key in self._cache:
            self._ttls[key] = ttl
            return True
        return False

    def get_stats(self) -> dict[str, int | float]:
        # Calculate hit rate
        total = self._stats.hits + self._stats.misses
        if total > 0:
            self._stats.hit_rate = self._stats.hits / total
        return self._stats.__dict__

    def get_size(self) -> int:
        return len(self._cache)

    def health_check(self) -> dict[str, str | int]:
        return {
            "status": "healthy",
            "cache_size": len(self._cache),
            "memory_usage": sum(len(str(v)) for v in self._cache.values()),
        }

    def clear_pattern(self, pattern: str) -> int:
        import fnmatch

        keys_to_delete = [k for k in self._cache if fnmatch.fnmatch(k, pattern)]
        for key in keys_to_delete:
            self.delete(key)
        return len(keys_to_delete)

    def get_keys(self) -> list[str]:
        return list(self._cache.keys())

    def clear_stats(self) -> None:
        self._stats = CacheStats()


class TestICacheManagerContract:
    """Test ICacheManager interface contract"""

    @pytest.fixture
    def cache_manager(self) -> MockCacheManager:
        """Provide cache manager instance"""
        return MockCacheManager()

    def test_basic_operations(self, cache_manager: MockCacheManager) -> None:
        """Test basic cache operations"""
        # Test set and get
        assert cache_manager.set("key1", "value1") is True
        assert cache_manager.get("key1") == "value1"

        # Test non-existent key
        assert cache_manager.get("nonexistent") is None
        assert cache_manager.get("nonexistent", "default") == "default"

        # Test existence check
        assert cache_manager.exists("key1") is True
        assert cache_manager.exists("nonexistent") is False

        # Test delete
        assert cache_manager.delete("key1") is True
        assert cache_manager.delete("nonexistent") is False
        assert cache_manager.exists("key1") is False

    def test_batch_operations(self, cache_manager: MockCacheManager) -> None:
        """Test batch operations"""
        # Batch set
        data: dict[str, Any] = {"key1": "value1", "key2": "value2", "key3": "value3"}
        assert cache_manager.set_many(data) is True

        # Batch get
        result = cache_manager.get_many(["key1", "key2", "nonexistent"])
        assert result["key1"] == "value1"
        assert result["key2"] == "value2"
        assert result["nonexistent"] is None

        # Batch delete
        deleted_count = cache_manager.delete_many(["key1", "key3", "nonexistent"])
        assert deleted_count == 2
        assert cache_manager.exists("key1") is False
        assert cache_manager.exists("key2") is True
        assert cache_manager.exists("key3") is False

    def test_clear_operation(self, cache_manager: MockCacheManager) -> None:
        """Test clear operation"""
        # Set some data
        cache_manager.set("key1", "value1")
        cache_manager.set("key2", "value2")
        assert cache_manager.exists("key1") is True
        assert cache_manager.exists("key2") is True

        # Clear cache
        cache_manager.clear()
        assert cache_manager.exists("key1") is False
        assert cache_manager.exists("key2") is False

    def test_stats_functionality(self, cache_manager: MockCacheManager) -> None:
        """Test statistics functionality"""
        # Initial stats
        stats = cache_manager.get_stats()
        assert stats["hits"] == 0
        assert stats["misses"] == 0
        assert stats["hit_rate"] == 0.0

        # Perform some operations
        cache_manager.set("key1", "value1")
        cache_manager.get("key1")  # Hit
        cache_manager.get("nonexistent")  # Miss

        # Check stats
        stats = cache_manager.get_stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 1
        assert stats["hit_rate"] == 0.5
        assert stats["total_keys"] == 1

        # Clear stats
        cache_manager.clear_stats()
        stats = cache_manager.get_stats()
        assert stats["hits"] == 0
        assert stats["misses"] == 0
        assert stats["hit_rate"] == 0.0

    def test_ttl_parameter_acceptance(self, cache_manager: MockCacheManager) -> None:
        """Test TTL parameter acceptance"""

        # Test integer TTL
        assert cache_manager.set("key1", "value1", ttl=3600)

        # Test timedelta TTL
        assert cache_manager.set("key2", "value2", ttl=timedelta(hours=1))

        # Test None TTL (never expires)
        assert cache_manager.set("key3", "value3", ttl=None)

        # Verify data exists
        assert cache_manager.exists("key1")
        assert cache_manager.exists("key2")
        assert cache_manager.exists("key3")

        # Test TTL get and set
        ttl1 = cache_manager.get_ttl("key1")
        assert ttl1 == 3600

        ttl3 = cache_manager.get_ttl("key3")
        assert ttl3 == -1  # Never expires

        # Test set TTL
        assert cache_manager.set_ttl("key1", 7200)
        assert cache_manager.get_ttl("key1") == 7200

"""ICacheManager接口测试

测试缓存管理接口的定义和契约验证.
"""

from abc import ABC
from datetime import timedelta

import pytest

from zinfra.interfaces.i_cache_manager import CacheStats, ICacheManager


class TestICacheManagerInterface:
    """测试ICacheManager接口定义"""

    def test_interface_is_abstract(self):
        """测试接口是抽象类"""
        assert issubclass(ICacheManager, ABC)

        # 验证不能直接实例�?        with pytest.raises(TypeError):
            ICacheManager()

    def test_interface_has_required_methods(self):
        """测试接口包含必需的抽象方�?""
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
        ]

        for method_name in required_methods:
            assert hasattr(ICacheManager, method_name)
            method = getattr(ICacheManager, method_name)
            assert getattr(method, "__isabstractmethod__", False), (
                f"{method_name} should be abstract"
            )

    def test_cache_stats_dataclass(self):
        """测试CacheStats数据�?""
        stats = CacheStats()

        # 验证默认�?        assert stats.hits == 0
        assert stats.misses == 0
        assert stats.hit_rate == 0.0
        assert stats.total_keys == 0
        assert stats.memory_usage == 0
        assert stats.evictions == 0

        # 验证可以设置�?        stats = CacheStats(hits=10, misses=5, hit_rate=0.67)
        assert stats.hits == 10
        assert stats.misses == 5
        assert stats.hit_rate == 0.67


class MockCacheManager(ICacheManager):
    """ICacheManager的模拟实现，用于测试"""

    def __init__(self):
        self._cache = {}
        self._stats = CacheStats()
        self._ttls = {}  # 存储TTL信息

    def get(self, key: str, default=None):
        if key in self._cache:
            self._stats.hits += 1
            return self._cache[key]
        else:
            self._stats.misses += 1
            return default

    def set(self, key: str, value, ttl=None):
        self._cache[key] = value
        if ttl is not None:
            self._ttls[key] = ttl
        self._stats.total_keys = len(self._cache)
        return True

    def delete(self, key: str):
        if key in self._cache:
            del self._cache[key]
            if key in self._ttls:
                del self._ttls[key]
            self._stats.total_keys = len(self._cache)
            return True
        return False

    def exists(self, key: str):
        return key in self._cache

    def clear(self, pattern=None):
        if pattern is None:
            count = len(self._cache)
            self._cache.clear()
            self._ttls.clear()
            self._stats.total_keys = 0
            self._stats.evictions += count
            return count
        else:
            # 简单模式匹�?            import fnmatch

            keys_to_delete = [k for k in self._cache.keys() if fnmatch.fnmatch(k, pattern)]
            for key in keys_to_delete:
                self.delete(key)
            return len(keys_to_delete)

    def get_many(self, keys):
        return {key: self.get(key) for key in keys}

    def set_many(self, mapping, ttl=None):
        for key, value in mapping.items():
            self.set(key, value, ttl)
        return True

    def delete_many(self, keys):
        deleted = 0
        for key in keys:
            if self.delete(key):
                deleted += 1
        return deleted

    def get_ttl(self, key: str):
        if key not in self._cache:
            return None
        return self._ttls.get(key, -1)  # -1表示永不过期

    def set_ttl(self, key: str, ttl):
        if key in self._cache:
            self._ttls[key] = ttl
            return True
        return False

    def get_stats(self):
        # 计算命中�?        total = self._stats.hits + self._stats.misses
        if total > 0:
            self._stats.hit_rate = self._stats.hits / total
        return self._stats.__dict__

    def get_size(self):
        return len(self._cache)

    def health_check(self):
        return {
            "status": "healthy",
            "cache_size": len(self._cache),
            "memory_usage": sum(len(str(v)) for v in self._cache.values()),
        }

    def clear_pattern(self, pattern: str):
        import fnmatch

        keys_to_delete = [k for k in self._cache.keys() if fnmatch.fnmatch(k, pattern)]
        for key in keys_to_delete:
            self.delete(key)
        return len(keys_to_delete)

    def clear_stats(self):
        self._stats = CacheStats()


class TestICacheManagerContract:
    """测试ICacheManager接口契约"""

    @pytest.fixture
    def cache_manager(self):
        """提供缓存管理器实�?""
        return MockCacheManager()

    def test_basic_operations(self, cache_manager):
        """测试基本缓存操作"""
        # 测试设置和获�?        assert cache_manager.set("key1", "value1") is True
        assert cache_manager.get("key1") == "value1"

        # 测试不存在的�?        assert cache_manager.get("nonexistent") is None
        assert cache_manager.get("nonexistent", "default") == "default"

        # 测试存在性检�?        assert cache_manager.exists("key1") is True
        assert cache_manager.exists("nonexistent") is False

        # 测试删除
        assert cache_manager.delete("key1") is True
        assert cache_manager.delete("nonexistent") is False
        assert cache_manager.exists("key1") is False

    def test_batch_operations(self, cache_manager):
        """测试批量操作"""
        # 批量设置
        data = {"key1": "value1", "key2": "value2", "key3": "value3"}
        assert cache_manager.set_many(data) is True

        # 批量获取
        result = cache_manager.get_many(["key1", "key2", "nonexistent"])
        assert result["key1"] == "value1"
        assert result["key2"] == "value2"
        assert result["nonexistent"] is None

        # 批量删除
        deleted_count = cache_manager.delete_many(["key1", "key3", "nonexistent"])
        assert deleted_count == 2
        assert cache_manager.exists("key1") is False
        assert cache_manager.exists("key2") is True
        assert cache_manager.exists("key3") is False

    def test_clear_operation(self, cache_manager):
        """测试清空操作"""
        # 设置一些数�?        cache_manager.set("key1", "value1")
        cache_manager.set("key2", "value2")
        assert cache_manager.exists("key1") is True
        assert cache_manager.exists("key2") is True

        # 清空缓存
        cache_manager.clear()
        assert cache_manager.exists("key1") is False
        assert cache_manager.exists("key2") is False

    def test_stats_functionality(self, cache_manager):
        """测试统计功能"""
        # 初始统计
        stats = cache_manager.get_stats()
        assert stats["hits"] == 0
        assert stats["misses"] == 0
        assert stats["hit_rate"] == 0.0

        # 执行一些操�?        cache_manager.set("key1", "value1")
        cache_manager.get("key1")  # 命中
        cache_manager.get("nonexistent")  # 未命�?
        # 检查统�?        stats = cache_manager.get_stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 1
        assert stats["hit_rate"] == 0.5
        assert stats["total_keys"] == 1

        # 清空统计
        cache_manager.clear_stats()
        stats = cache_manager.get_stats()
        assert stats["hits"] == 0
        assert stats["misses"] == 0
        assert stats["hit_rate"] == 0.0

    def test_ttl_parameter_acceptance(self, cache_manager):
        """测试TTL参数接受�?""

        # 测试整数TTL
        assert cache_manager.set("key1", "value1", ttl=3600)

        # 测试timedelta TTL
        assert cache_manager.set("key2", "value2", ttl=timedelta(hours=1))

        # 测试None TTL（永不过期）
        assert cache_manager.set("key3", "value3", ttl=None)

        # 验证数据存在
        assert cache_manager.exists("key1")
        assert cache_manager.exists("key2")
        assert cache_manager.exists("key3")

        # 测试TTL获取和设�?        ttl1 = cache_manager.get_ttl("key1")
        assert ttl1 == 3600

        ttl3 = cache_manager.get_ttl("key3")
        assert ttl3 == -1  # 永不过期

        # 测试设置TTL
        assert cache_manager.set_ttl("key1", 7200)
        assert cache_manager.get_ttl("key1") == 7200

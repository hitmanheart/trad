#!/usr/bin/env python3
"""
重构后的缓存实现示例

展示缓存实现的最佳实践，提供统一的错误处理、性能监控和连接管理。
"""

import json
import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from typing import Any

# 检测Redis和MongoDB的可用性
try:
    import redis

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

MONGO_AVAILABLE = False  # MongoDB支持未实现

logger = logging.getLogger(__name__)


class BaseCache(ABC):
    """缓存基类"""

    def __init__(self, cache_name: str):
        self.cache_name = cache_name
        self.logger = logging.getLogger(f"{__name__}.{cache_name}")

    @abstractmethod
    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        pass

    @abstractmethod
    def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """设置缓存值"""
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存值"""
        pass

    @abstractmethod
    def close(self):
        """关闭缓存连接"""
        pass


class RefactoredMemoryCache(BaseCache):
    """重构后的内存缓存实现"""

    def __init__(self, capacity: int = 1000, default_ttl: int = 3600):
        super().__init__("MemoryCache")
        self.capacity = capacity
        self.default_ttl = default_ttl
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        with self._lock:
            if key not in self._cache:
                return None

            item = self._cache[key]
            # 检查是否过期
            if time.time() > item["expire_time"]:
                del self._cache[key]
                return None

            # 更新访问时间（LRU）
            self._cache.move_to_end(key)
            return item["value"]

    def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """设置缓存值"""
        with self._lock:
            if ttl is None:
                ttl = self.default_ttl

            # 如果缓存已满且key不存在，清理LRU
            if len(self._cache) >= self.capacity and key not in self._cache:
                self._cleanup_lru()

            self._cache[key] = {
                "value": value,
                "expire_time": time.time() + ttl,
            }
            self._cache.move_to_end(key)
            return True

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False

    def _cleanup_lru(self):
        """LRU清理"""
        if not self._cache:
            return
        self._cache.popitem(last=False)

    def clear(self) -> bool:
        """清空缓存"""
        with self._lock:
            self._cache.clear()
            return True

    def size(self) -> int:
        """获取当前缓存大小"""
        with self._lock:
            return len(self._cache)


class RefactoredRedisCache(BaseCache):
    """重构后的Redis缓存实现"""

    def __init__(
        self,
        host: str = "redis",
        port: int = 6379,
        db: int = 0,
        password: str | None = None,
        default_ttl: int = 3600,
    ):
        super().__init__("RedisCache")
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.default_ttl = default_ttl
        self.redis_client = None

        if REDIS_AVAILABLE:
            self._connect()

    def _connect(self) -> bool:
        """建立Redis连接"""
        if not REDIS_AVAILABLE:
            return False

        try:
            pool = redis.ConnectionPool(
                host=self.host,
                port=self.port,
                db=self.db,
                password=self.password,
                max_connections=50,
                decode_responses=True,
            )
            self.redis_client = redis.Redis(connection_pool=pool)
            self.redis_client.ping()
            return True
        except Exception as e:
            self.logger.error(f"Redis连接失败: {e}")
            return False

    def close(self):
        """关闭Redis连接"""
        if self.redis_client:
            self.redis_client.connection_pool.disconnect()
            self.redis_client = None

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        if not self.redis_client:
            return None

        value = self.redis_client.get(key)
        if value is None:
            return None

        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value

    def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """设置缓存值"""
        if not self.redis_client:
            return False

        if not isinstance(value, (str, bytes, int, float)):
            value_to_set = json.dumps(value)
        else:
            value_to_set = value

        effective_ttl = ttl if ttl is not None else self.default_ttl

        if effective_ttl > 0:
            self.redis_client.setex(key, effective_ttl, value_to_set)
        else:
            self.redis_client.set(key, value_to_set)
        return True

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        if not self.redis_client:
            return False
        return bool(self.redis_client.delete(key))

    def clear(self) -> bool:
        """清空数据库"""
        if not self.redis_client:
            return False
        return self.redis_client.flushdb()

    def ttl(self, key: str) -> int:
        """获取TTL"""
        if not self.redis_client:
            return -1
        return self.redis_client.ttl(key)


class RefactoredDataCache:
    """重构后的多层缓存实现"""

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}

        # 初始化缓存层
        self.memory_cache = RefactoredMemoryCache(
            capacity=self.config.get("memory_capacity", 1000)
        )

        redis_config = self.config.get("redis", {})
        self.redis_cache = (
            RefactoredRedisCache(
                host=redis_config.get("host", "redis"),
                port=redis_config.get("port", 6379),
                db=redis_config.get("db", 0),
                password=redis_config.get("password"),
            )
            if REDIS_AVAILABLE
            else None
        )

        # 缓存层声明，按优先级排序
        self.cache_layers = [cache for cache in [self.memory_cache, self.redis_cache] if cache]

        # 本地字典作为最后的降级选项
        self._kv_dict: dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        """获取缓存值"""
        # 按优先级从缓存层获取
        for i, cache in enumerate(self.cache_layers):
            value = cache.get(key)
            if value is not None:
                # 回填到上级缓存
                self._backfill_upper_caches(key, value, i)
                return value

        # 最后尝试本地字典
        return self._kv_dict.get(key, default)

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        """设置缓存值"""
        # 更新所有缓存层
        for cache in self.cache_layers:
            cache.set(key, value, ttl)

        # 更新本地字典作为最后保障
        self._kv_dict[key] = value

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        success = True
        for cache in self.cache_layers:
            if not cache.delete(key):
                success = False

        # 从本地字典删除
        self._kv_dict.pop(key, None)
        return success

    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量获取"""
        result = {}
        for key in keys:
            result[key] = self.get(key)
        return result

    def set_many(self, mapping: dict[str, Any], ttl: int | None = None) -> bool:
        """批量设置"""
        # 更新本地字典
        self._kv_dict.update(mapping)

        success = True
        for key, value in mapping.items():
            if not self.set(key, value, ttl):
                success = False
        return success

    def delete_many(self, keys: list[str]) -> bool:
        """批量删除"""
        # 从本地字典删除
        for key in keys:
            self._kv_dict.pop(key, None)

        success = True
        for key in keys:
            if not self.delete(key):
                success = False
        return success

    def _backfill_upper_caches(self, key: str, value: Any, start_index: int):
        """回填到上级缓存"""
        for i in range(start_index):
            try:
                self.cache_layers[i].set(key, value)
            except Exception:
                pass  # 回填失败不影响主流程

    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        stats = {}
        for cache in self.cache_layers:
            if hasattr(cache, "get_stats"):
                stats[cache.cache_name] = cache.get_stats()

        stats["local_dict_size"] = len(self._kv_dict)
        return stats

    def close(self):
        """关闭所有缓存连接"""
        for cache in self.cache_layers:
            cache.close()


# 使用示例
if __name__ == "__main__":
    # 创建重构后的缓存实例
    cache = RefactoredDataCache(
        {"memory_capacity": 1000, "redis": {"host": "redis", "port": 6379, "db": 0}}
    )

    # 基本操作
    cache.set("test_key", {"data": "test_value"}, ttl=300)
    value = cache.get("test_key")
    print(f"Retrieved value: {value}")

    # 批量操作
    cache.set_many({"key1": "value1", "key2": "value2", "key3": "value3"})

    batch_results = cache.get_many(["key1", "key2", "key3", "nonexistent"])
    print(f"Batch results: {batch_results}")

    # 获取统计信息
    stats = cache.get_stats()
    print(f"Cache stats: {stats}")

    # 清理
    cache.close()

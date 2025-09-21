#!/usr/bin/env python3
"""
重构后的缓存实现示例

展示如何使用CacheOperationTemplate消除重复代码，
提供统一的错误处理、性能监控和连接管理。
"""

import json
import threading
import time
from collections import OrderedDict
from typing import Any

from core.cache.cache_operation_template import (
    BatchOperationTemplate,
    CacheOperationTemplate,
    cache_operation_handler,
)

# 检测Redis和MongoDB的可用性
try:
    import redis

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

MONGO_AVAILABLE = False  # MongoDB支持未实现


class RefactoredMemoryCache(CacheOperationTemplate[Any]):
    "éæåçåå­ç¼å­å®ç° - æ¶é¤éå¤çéè¯¯å¤çåæ§è½çæ§ä»£ç"

    def __init__(self, capacity: int = 1000, default_ttl: int = 3600):
        super().__init__("MemoryCache")
        self.capacity = capacity
        self.default_ttl = default_ttl
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.RLock()
        # åå­ç¼å­æ»æ¯èæ¥ç?        self.connection_manager.record_connection_attempt(True)

    def _connect(self) -> bool:
        "åå­ç¼å­æ éèæ¥"
        return True

    def _disconnect(self):
        "åå­ç¼å­æ éæ­å¼èæ¥"
        pass

    def _get_impl(self, key: str) -> Any | None:
        "è·åå®ç° - æ éå¤çéè¯¯å¤çä»£ç"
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

    def _set_impl(self, key: str, value: Any, ttl: int | None = None) -> bool:
        "è®¾ç½®å®ç° - æ éå¤çéè¯¯å¤çä»£ç"
        with self._lock:
            if ttl is None:
                ttl = self.default_ttl

            # å¦æç¼å­å·²æ»ï¼4¸keyä¸å­å¨ï¼åæ¸çææ§çæç®
            if len(self._cache) >= self.capacity and key not in self._cache:
                self._cleanup_lru()

            self._cache[key] = {
                "value": value,
                "expire_time": time.time() + ttl,
            }
            self._cache.move_to_end(key)
            return True

    def _delete_impl(self, key: str) -> bool:
        "å é¤å®ç° - æ éå¤çéè¯¯å¤çä»£ç"
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False

    def _cleanup_lru(self):
        "LRUæ¸çç­ç¥"
        if not self._cache:
            return
        self._cache.popitem(last=False)

    @cache_operation_handler("clear")
    def clear(self) -> bool:
        "æ¸ç©ºææç¼å­?"
        with self._lock:
            self._cache.clear()
            return True

    @cache_operation_handler("size")
    def size(self) -> int:
        """获取当前缓存大小"""
        with self._lock:
            return len(self._cache)


class RefactoredRedisCache(CacheOperationTemplate[Any]):
    """重构后的Redis缓存实现 - 消除重复的抽象目的和错误处理代码"""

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
        "å»ºç«Redisèæ¥"
        if not REDIS_AVAILABLE:
            self.connection_manager.record_connection_attempt(False)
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
            self.connection_manager.record_connection_attempt(True)
            return True
        except Exception:
            self.connection_manager.record_connection_attempt(False)
            return False

    def _disconnect(self):
        "æ­å¼Redisèæ¥"
        if self.redis_client:
            self.redis_client.connection_pool.disconnect()
            self.redis_client = None

    def _get_impl(self, key: str) -> Any | None:
        "è·åå®ç° - æ éå¤çJSONå¤çåéè¯¯å¤çä»£ç ?"
        value = self.redis_client.get(key)
        if value is None:
            return None

        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value

    def _set_impl(self, key: str, value: Any, ttl: int | None = None) -> bool:
        "è®¾ç½®å®ç° - æ éå¤çJSONåºåååTTLå¤çä»£ç"
        if not isinstance(value, str | bytes | int | float):
            value_to_set = json.dumps(value)
        else:
            value_to_set = value

        effective_ttl = ttl if ttl is not None else self.default_ttl

        if effective_ttl > 0:
            self.redis_client.setex(key, effective_ttl, value_to_set)
        else:
            self.redis_client.set(key, value_to_set)
        return True

    def _delete_impl(self, key: str) -> bool:
        "å é¤å®ç° - æ éå¤çéè¯¯å¤çä»£ç"
        return bool(self.redis_client.delete(key))

    @cache_operation_handler("clear")
    def clear(self) -> bool:
        "æ¸ç©ºå½åæ°æ®åº?"
        with self.connection_manager.safe_operation() as can_operate:
            if not can_operate:
                return False
            return self.redis_client.flushdb()

    @cache_operation_handler("ttl")
    def ttl(self, key: str) -> int:
        "è·åTTL"
        with self.connection_manager.safe_operation() as can_operate:
            if not can_operate:
                return -1
            return self.redis_client.ttl(key)


class RefactoredDataCache:
    "éæåçä¸å±ç¼å­å®ç° - æ¶é¤éå¤çæ¹éæä½åååé»è¾"

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}

        # åå§åç¼å­å±
        self.memory_cache = RefactoredMemoryCache(capacity=self.config.get("memory_capacity", 1000))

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
        """获取缓存值 - 使用统一的多层获取逻辑"""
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
        "è®¾ç½®ç¼å­å?- åå¥ææå¯ç¨ç¼å­å±"
        # åå¥ææç¼å­å±
        for cache in self.cache_layers:
            cache.set(key, value, ttl)

        # æ»æ¯åå¥æ¬å°å­å¸ä½ä¸ºæåäé?        self._kv_dict[key] = value

    def delete(self, key: str) -> bool:
        "å é¤ç¼å­å?- ä»ææç¼å­å±å é¤"
        success = True
        for cache in self.cache_layers:
            if not cache.delete(key):
                success = False

        # ä»æ¬å°å­å¸å é?        self._kv_dict.pop(key, None)
        return success

    def get_many(self, keys: list[str]) -> dict[str, Any]:
        "批量获取 - 使用统一的批量操作模板"
        return BatchOperationTemplate.batch_get_template(
            self.cache_layers + [self._create_dict_cache_adapter()],
            keys,
            self.memory_cache.metrics if self.memory_cache else None,
        )

    def set_many(self, mapping: dict[str, Any], ttl: int | None = None) -> bool:
        "批量设置 - 使用统一的批量操作模板"
        # 更新本地字典
        self._kv_dict.update(mapping)

        return BatchOperationTemplate.batch_set_template(
            self.cache_layers,
            mapping,
            ttl,
            self.memory_cache.metrics if self.memory_cache else None,
        )

    def delete_many(self, keys: list[str]) -> bool:
        "批量删除 - 使用统一的批量操作模板"
        # 从本地字典删除
        for key in keys:
            self._kv_dict.pop(key, None)

        return BatchOperationTemplate.batch_delete_template(
            self.cache_layers, keys, self.memory_cache.metrics if self.memory_cache else None
        )

    def _backfill_upper_caches(self, key: str, value: Any, start_index: int):
        "ååå°ä¸çº§ç¼å­?"
        for i in range(start_index):
            try:
                self.cache_layers[i].set(key, value)
            except Exception:
                pass  # ååå¤±è´¥ä¸å½±åä¸»æµç¨

    def _create_dict_cache_adapter(self):
        "åå»ºå­å¸ç¼å­ééå?"

        class DictCacheAdapter:
            def __init__(self, kv_dict):
                self.kv_dict = kv_dict

            def get(self, key: str):
                return self.kv_dict.get(key)

        return DictCacheAdapter(self._kv_dict)

    def get_stats(self) -> dict[str, Any]:
        "è·åææç¼å­å±çç»è®äæ?"
        stats = {}
        for cache in self.cache_layers:
            if hasattr(cache, "get_stats"):
                stats[cache.cache_name] = cache.get_stats()

        stats["local_dict_size"] = len(self._kv_dict)
        return stats

    def close(self):
        "å³é­ææç¼å­èæ?"
        for cache in self.cache_layers:
            cache.close()


# ä½ç¨ç¤ºä¾
if __name__ == "__main__":
    # åå»ºéæåçç¼å­å®ä¾
    cache = RefactoredDataCache(
        {"memory_capacity": 1000, "redis": {"host": "redis", "port": 6379, "db": 0}}
    )

    # åºæ¬æä½
    cache.set("test_key", {"data": "test_value"}, ttl=300)
    value = cache.get("test_key")
    print(f"Retrieved value: {value}")

    # æ¹éæä½
    cache.set_many({"key1": "value1", "key2": "value2", "key3": "value3"})

    batch_results = cache.get_many(["key1", "key2", "key3", "nonexistent"])
    print(f"Batch results: {batch_results}")

    # è·åç»è®äæ¯
    stats = cache.get_stats()
    print(f"Cache stats: {stats}")

    # æ¸ç
    cache.close()

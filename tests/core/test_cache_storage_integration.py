#!/usr/bin/env python3
"""
缓存和存储管理集成测试

本模块提供缓存系统、存储管理、数据持久化等功能的集成测试。
测试覆盖：
- 多级缓存策略
- 缓存一致性和同步
- 存储引擎集成
- 数据分片和复制
- 缓存预热和失效
- 存储性能优化
- 数据备份和恢复
- 分布式缓存协调
"""

import hashlib
import pickle
import random
import threading
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


# 枚举类定义
class CacheLevel(Enum):
    """缓存级别枚举"""

    L1_MEMORY = "l1_memory"
    L2_REDIS = "l2_redis"
    L3_DISK = "l3_disk"
    L4_REMOTE = "l4_remote"


class CachePolicy(Enum):
    """缓存策略枚举"""

    LRU = "lru"  # Least Recently Used
    LFU = "lfu"  # Least Frequently Used
    FIFO = "fifo"  # First In First Out
    TTL = "ttl"  # Time To Live
    RANDOM = "random"
    ADAPTIVE = "adaptive"


class StorageEngine(Enum):
    """存储引擎枚举"""

    MEMORY = "memory"
    REDIS = "redis"
    MONGODB = "mongodb"
    POSTGRESQL = "postgresql"
    ELASTICSEARCH = "elasticsearch"
    FILE_SYSTEM = "file_system"


class ConsistencyLevel(Enum):
    """一致性级别枚举"""

    EVENTUAL = "eventual"
    STRONG = "strong"
    WEAK = "weak"
    CAUSAL = "causal"


class ReplicationStrategy(Enum):
    """复制策略枚举"""

    MASTER_SLAVE = "master_slave"
    MASTER_MASTER = "master_master"
    SHARDED = "sharded"
    CONSISTENT_HASH = "consistent_hash"


class CacheEventType(Enum):
    """缓存事件类型枚举"""

    HIT = "hit"
    MISS = "miss"
    SET = "set"
    DELETE = "delete"
    EXPIRE = "expire"
    EVICT = "evict"
    INVALIDATE = "invalidate"


# 数据类定义
@dataclass
class CacheEntry:
    """缓存条目数据类"""

    key: str
    value: Any
    created_at: datetime = field(default_factory=datetime.now)
    last_accessed: datetime = field(default_factory=datetime.now)
    access_count: int = 0
    ttl: float | None = None
    size: int = 0
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.size == 0:
            self.size = len(pickle.dumps(self.value))

    @property
    def is_expired(self) -> bool:
        if self.ttl is None:
            return False
        return (datetime.now() - self.created_at).total_seconds() > self.ttl

    @property
    def age_seconds(self) -> float:
        return (datetime.now() - self.created_at).total_seconds()

    def touch(self):
        """更新访问时间和计数"""
        self.last_accessed = datetime.now()
        self.access_count += 1


@dataclass
class CacheStats:
    """缓存统计数据类"""

    hits: int = 0
    misses: int = 0
    sets: int = 0
    deletes: int = 0
    evictions: int = 0
    expirations: int = 0
    total_size: int = 0
    entry_count: int = 0
    avg_access_time: float = 0.0
    hit_rate: float = 0.0

    def update_hit_rate(self):
        total_requests = self.hits + self.misses
        self.hit_rate = (self.hits / total_requests) * 100 if total_requests > 0 else 0.0


@dataclass
class StorageConfig:
    """存储配置数据类"""

    engine: StorageEngine
    connection_string: str
    max_connections: int = 10
    timeout: float = 30.0
    retry_count: int = 3
    batch_size: int = 1000
    compression: bool = False
    encryption: bool = False
    replication_factor: int = 1
    consistency_level: ConsistencyLevel = ConsistencyLevel.EVENTUAL
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ShardConfig:
    """分片配置数据类"""

    shard_count: int
    hash_function: str = "md5"
    replication_factor: int = 1
    virtual_nodes: int = 100
    consistent_hashing: bool = True
    auto_rebalance: bool = True


@dataclass
class CacheEvent:
    """缓存事件数据类"""

    event_type: CacheEventType
    key: str
    cache_level: CacheLevel
    timestamp: datetime = field(default_factory=datetime.now)
    processing_time: float = 0.0
    hit: bool = False
    size: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


# 模拟类定义
class MockMemoryCache:
    """模拟内存缓存"""

    def __init__(self, max_size: int = 1000, policy: CachePolicy = CachePolicy.LRU):
        self.max_size = max_size
        self.policy = policy
        self.cache = OrderedDict() if policy == CachePolicy.LRU else {}
        self.stats = CacheStats()
        self.events = []
        self._lock = threading.RLock()

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        start_time = time.time()

        with self._lock:
            if key in self.cache:
                entry = self.cache[key]

                # 检查是否过期
                if entry.is_expired:
                    self._remove_entry(key, CacheEventType.EXPIRE)
                    self.stats.misses += 1
                    self._record_event(CacheEventType.MISS, key, time.time() - start_time)
                    return None

                # 更新访问信息
                entry.touch()

                # LRU策略：移动到末尾
                if self.policy == CachePolicy.LRU:
                    self.cache.move_to_end(key)

                self.stats.hits += 1
                self.stats.update_hit_rate()
                self._record_event(CacheEventType.HIT, key, time.time() - start_time, hit=True)

                return entry.value
            else:
                self.stats.misses += 1
                self.stats.update_hit_rate()
                self._record_event(CacheEventType.MISS, key, time.time() - start_time)
                return None

    def set(self, key: str, value: Any, ttl: float | None = None, tags: list[str] = None) -> bool:
        """设置缓存值"""
        start_time = time.time()

        with self._lock:
            entry = CacheEntry(key=key, value=value, ttl=ttl, tags=tags or [])

            # 检查是否需要驱逐
            if len(self.cache) >= self.max_size and key not in self.cache:
                self._evict_entries(1)

            # 更新统计
            if key in self.cache:
                old_entry = self.cache[key]
                self.stats.total_size -= old_entry.size
            else:
                self.stats.entry_count += 1

            self.cache[key] = entry
            self.stats.total_size += entry.size
            self.stats.sets += 1

            # LRU策略：移动到末尾
            if self.policy == CachePolicy.LRU:
                self.cache.move_to_end(key)

            self._record_event(CacheEventType.SET, key, time.time() - start_time, size=entry.size)
            return True

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        start_time = time.time()

        with self._lock:
            if key in self.cache:
                self._remove_entry(key, CacheEventType.DELETE)
                self._record_event(CacheEventType.DELETE, key, time.time() - start_time)
                return True
            return False

    def clear(self):
        """清空缓存"""
        with self._lock:
            self.cache.clear()
            self.stats = CacheStats()
            self.events.clear()

    def invalidate_by_tags(self, tags: list[str]) -> int:
        """根据标签失效缓存"""
        invalidated = 0

        with self._lock:
            keys_to_remove = []
            for key, entry in self.cache.items():
                if any(tag in entry.tags for tag in tags):
                    keys_to_remove.append(key)

            for key in keys_to_remove:
                self._remove_entry(key, CacheEventType.INVALIDATE)
                invalidated += 1

        return invalidated

    def _evict_entries(self, count: int):
        """驱逐缓存条目"""
        evicted = 0

        if self.policy == CachePolicy.LRU:
            # LRU：删除最少使用的
            while evicted < count and self.cache:
                key = next(iter(self.cache))
                self._remove_entry(key, CacheEventType.EVICT)
                evicted += 1

        elif self.policy == CachePolicy.LFU:
            # LFU：删除访问频率最低的
            if self.cache:
                sorted_entries = sorted(self.cache.items(), key=lambda x: x[1].access_count)
                for key, _ in sorted_entries[:count]:
                    self._remove_entry(key, CacheEventType.EVICT)
                    evicted += 1

        elif self.policy == CachePolicy.RANDOM:
            # 随机删除
            keys = list(self.cache.keys())
            for _ in range(min(count, len(keys))):
                key = random.choice(keys)
                keys.remove(key)
                self._remove_entry(key, CacheEventType.EVICT)
                evicted += 1

    def _remove_entry(self, key: str, event_type: CacheEventType):
        """移除缓存条目"""
        if key in self.cache:
            entry = self.cache.pop(key)
            self.stats.total_size -= entry.size
            self.stats.entry_count -= 1

            if event_type == CacheEventType.EVICT:
                self.stats.evictions += 1
            elif event_type == CacheEventType.EXPIRE:
                self.stats.expirations += 1
            elif event_type == CacheEventType.DELETE:
                self.stats.deletes += 1

    def _record_event(
        self,
        event_type: CacheEventType,
        key: str,
        processing_time: float,
        hit: bool = False,
        size: int = 0,
    ):
        """记录缓存事件"""
        event = CacheEvent(
            event_type=event_type,
            key=key,
            cache_level=CacheLevel.L1_MEMORY,
            processing_time=processing_time,
            hit=hit,
            size=size,
        )
        self.events.append(event)

    def get_stats(self) -> CacheStats:
        """获取缓存统计"""
        with self._lock:
            return self.stats


class MockRedisCache:
    """模拟Redis缓存"""

    def __init__(self, host: str = "localhost", port: int = 6379, db: int = 0):
        self.host = host
        self.port = port
        self.db = db
        self.data = {}  # 模拟Redis数据存储
        self.expiry = {}  # 模拟过期时间
        self.stats = CacheStats()
        self.events = []
        self._lock = threading.RLock()
        self.connection_pool_size = 10
        self.active_connections = 0

    def connect(self) -> bool:
        """连接Redis"""
        # 模拟连接延迟
        time.sleep(0.001)
        self.active_connections += 1
        return True

    def disconnect(self):
        """断开连接"""
        self.active_connections = max(0, self.active_connections - 1)

    def get(self, key: str) -> Any | None:
        """获取值"""
        start_time = time.time()

        with self._lock:
            # 检查过期
            if key in self.expiry and datetime.now() > self.expiry[key]:
                self._remove_key(key, CacheEventType.EXPIRE)
                self.stats.misses += 1
                self._record_event(CacheEventType.MISS, key, time.time() - start_time)
                return None

            if key in self.data:
                self.stats.hits += 1
                self.stats.update_hit_rate()
                self._record_event(CacheEventType.HIT, key, time.time() - start_time, hit=True)
                return self.data[key]
            else:
                self.stats.misses += 1
                self.stats.update_hit_rate()
                self._record_event(CacheEventType.MISS, key, time.time() - start_time)
                return None

    def set(self, key: str, value: Any, ex: int | None = None) -> bool:
        """设置值"""
        start_time = time.time()

        with self._lock:
            self.data[key] = value

            if ex is not None:
                self.expiry[key] = datetime.now() + timedelta(seconds=ex)
            elif key in self.expiry:
                del self.expiry[key]

            self.stats.sets += 1
            size = len(pickle.dumps(value))
            self.stats.total_size += size

            if key not in self.data:
                self.stats.entry_count += 1

            self._record_event(CacheEventType.SET, key, time.time() - start_time, size=size)
            return True

    def delete(self, key: str) -> bool:
        """删除值"""
        start_time = time.time()

        with self._lock:
            if key in self.data:
                self._remove_key(key, CacheEventType.DELETE)
                self._record_event(CacheEventType.DELETE, key, time.time() - start_time)
                return True
            return False

    def exists(self, key: str) -> bool:
        """检查键是否存在"""
        with self._lock:
            # 检查过期
            if key in self.expiry and datetime.now() > self.expiry[key]:
                self._remove_key(key, CacheEventType.EXPIRE)
                return False
            return key in self.data

    def expire(self, key: str, seconds: int) -> bool:
        """设置过期时间"""
        with self._lock:
            if key in self.data:
                self.expiry[key] = datetime.now() + timedelta(seconds=seconds)
                return True
            return False

    def ttl(self, key: str) -> int:
        """获取剩余生存时间"""
        with self._lock:
            if key not in self.data:
                return -2  # 键不存在

            if key not in self.expiry:
                return -1  # 没有过期时间

            remaining = (self.expiry[key] - datetime.now()).total_seconds()
            return max(0, int(remaining))

    def flushdb(self):
        """清空数据库"""
        with self._lock:
            self.data.clear()
            self.expiry.clear()
            self.stats = CacheStats()
            self.events.clear()

    def _remove_key(self, key: str, event_type: CacheEventType):
        """移除键"""
        if key in self.data:
            value = self.data.pop(key)
            size = len(pickle.dumps(value))
            self.stats.total_size -= size
            self.stats.entry_count -= 1

            if key in self.expiry:
                del self.expiry[key]

            if event_type == CacheEventType.EXPIRE:
                self.stats.expirations += 1
            elif event_type == CacheEventType.DELETE:
                self.stats.deletes += 1

    def _record_event(
        self,
        event_type: CacheEventType,
        key: str,
        processing_time: float,
        hit: bool = False,
        size: int = 0,
    ):
        """记录事件"""
        event = CacheEvent(
            event_type=event_type,
            key=key,
            cache_level=CacheLevel.L2_REDIS,
            processing_time=processing_time,
            hit=hit,
            size=size,
        )
        self.events.append(event)

    def get_stats(self) -> CacheStats:
        """获取统计信息"""
        with self._lock:
            return self.stats


class MockMultiLevelCache:
    """模拟多级缓存"""

    def __init__(self):
        self.l1_cache = MockMemoryCache(max_size=100, policy=CachePolicy.LRU)
        self.l2_cache = MockRedisCache()
        self.l3_cache = MockMemoryCache(max_size=1000, policy=CachePolicy.LFU)  # 模拟磁盘缓存
        self.stats = CacheStats()
        self.events = []
        self._lock = threading.RLock()

        # 缓存级别配置
        self.cache_levels = [
            (CacheLevel.L1_MEMORY, self.l1_cache),
            (CacheLevel.L2_REDIS, self.l2_cache),
            (CacheLevel.L3_DISK, self.l3_cache),
        ]

    def get(self, key: str) -> Any | None:
        """多级缓存获取"""
        start_time = time.time()

        with self._lock:
            # 从L1到L3依次查找
            for level, cache in self.cache_levels:
                value = cache.get(key)
                if value is not None:
                    # 缓存命中，将数据提升到更高级别的缓存
                    self._promote_to_higher_levels(key, value, level)

                    self.stats.hits += 1
                    self.stats.update_hit_rate()
                    self._record_event(
                        CacheEventType.HIT,
                        key,
                        time.time() - start_time,
                        hit=True,
                        cache_level=level,
                    )
                    return value

            # 所有级别都未命中
            self.stats.misses += 1
            self.stats.update_hit_rate()
            self._record_event(CacheEventType.MISS, key, time.time() - start_time)
            return None

    def set(self, key: str, value: Any, ttl: float | None = None) -> bool:
        """多级缓存设置"""
        start_time = time.time()

        with self._lock:
            success = True

            # 设置到所有级别
            for level, cache in self.cache_levels:
                try:
                    if hasattr(cache, "set"):
                        if level == CacheLevel.L2_REDIS and ttl:
                            cache.set(key, value, ex=int(ttl))
                        else:
                            cache.set(key, value, ttl=ttl)
                except Exception:
                    success = False

            if success:
                self.stats.sets += 1
                self._record_event(CacheEventType.SET, key, time.time() - start_time)

            return success

    def delete(self, key: str) -> bool:
        """多级缓存删除"""
        start_time = time.time()

        with self._lock:
            deleted = False

            # 从所有级别删除
            for level, cache in self.cache_levels:
                if cache.delete(key):
                    deleted = True

            if deleted:
                self.stats.deletes += 1
                self._record_event(CacheEventType.DELETE, key, time.time() - start_time)

            return deleted

    def invalidate_by_pattern(self, pattern: str) -> int:
        """根据模式失效缓存"""
        invalidated = 0

        with self._lock:
            for level, cache in self.cache_levels:
                if hasattr(cache, "cache"):
                    keys_to_remove = []
                    for key in cache.cache.keys():
                        if self._pattern_match(key, pattern):
                            keys_to_remove.append(key)

                    for key in keys_to_remove:
                        if cache.delete(key):
                            invalidated += 1

        return invalidated

    def _promote_to_higher_levels(self, key: str, value: Any, found_level: CacheLevel):
        """将数据提升到更高级别的缓存"""
        for level, cache in self.cache_levels:
            if level == found_level:
                break

            # 设置到更高级别的缓存
            try:
                cache.set(key, value)
            except Exception:
                pass  # 忽略设置失败

    def _pattern_match(self, key: str, pattern: str) -> bool:
        """简单的模式匹配"""
        if "*" in pattern:
            parts = pattern.split("*")
            if len(parts) == 2:
                return key.startswith(parts[0]) and key.endswith(parts[1])
        return key == pattern

    def _record_event(
        self,
        event_type: CacheEventType,
        key: str,
        processing_time: float,
        hit: bool = False,
        cache_level: CacheLevel = None,
    ):
        """记录事件"""
        event = CacheEvent(
            event_type=event_type,
            key=key,
            cache_level=cache_level or CacheLevel.L1_MEMORY,
            processing_time=processing_time,
            hit=hit,
        )
        self.events.append(event)

    def get_combined_stats(self) -> dict[str, CacheStats]:
        """获取所有级别的统计信息"""
        with self._lock:
            return {
                "l1_memory": self.l1_cache.get_stats(),
                "l2_redis": self.l2_cache.get_stats(),
                "l3_disk": self.l3_cache.get_stats(),
                "combined": self.stats,
            }


# 测试类
class TestCacheStorageBasic:
    """缓存和存储管理基础测试"""

    @pytest.fixture
    def cache_system(self):
        """创建缓存系统fixture"""
        return {
            "memory_cache": MockMemoryCache(max_size=50, policy=CachePolicy.LRU),
            "redis_cache": MockRedisCache(),
            "multi_level_cache": MockMultiLevelCache(),
        }

    def test_memory_cache_basic_operations(self, cache_system):
        """测试内存缓存基本操作"""
        cache = cache_system["memory_cache"]

        # 测试设置和获取
        assert cache.set("key1", "value1") is True
        assert cache.get("key1") == "value1"

        # 测试不存在的键
        assert cache.get("nonexistent") is None

        # 测试覆盖
        assert cache.set("key1", "new_value1") is True
        assert cache.get("key1") == "new_value1"

        # 测试删除
        assert cache.delete("key1") is True
        assert cache.get("key1") is None
        assert cache.delete("key1") is False  # 再次删除应该失败

        # 测试TTL
        assert cache.set("ttl_key", "ttl_value", ttl=0.1) is True
        assert cache.get("ttl_key") == "ttl_value"

        time.sleep(0.15)
        assert cache.get("ttl_key") is None  # 应该已过期

        # 验证统计信息
        stats = cache.get_stats()
        assert stats.hits > 0
        assert stats.misses > 0
        assert stats.sets > 0
        assert stats.deletes > 0
        assert stats.expirations > 0

        print("Memory cache basic operations test completed:")
        print(f"  - Hits: {stats.hits}")
        print(f"  - Misses: {stats.misses}")
        print(f"  - Hit rate: {stats.hit_rate:.2f}%")
        print(f"  - Sets: {stats.sets}")
        print(f"  - Deletes: {stats.deletes}")
        print(f"  - Expirations: {stats.expirations}")

    def test_redis_cache_operations(self, cache_system):
        """测试Redis缓存操作"""
        cache = cache_system["redis_cache"]

        # 连接测试
        assert cache.connect() is True

        # 基本操作
        assert cache.set("redis_key", "redis_value") is True
        assert cache.get("redis_key") == "redis_value"
        assert cache.exists("redis_key") is True

        # TTL测试
        assert cache.set("ttl_key", "ttl_value", ex=1) is True
        assert cache.ttl("ttl_key") > 0

        time.sleep(1.1)
        assert cache.get("ttl_key") is None
        assert cache.exists("ttl_key") is False

        # 过期设置
        cache.set("expire_key", "expire_value")
        assert cache.expire("expire_key", 1) is True
        assert cache.ttl("expire_key") > 0

        # 删除测试
        cache.set("delete_key", "delete_value")
        assert cache.delete("delete_key") is True
        assert cache.get("delete_key") is None

        # 清空数据库
        cache.flushdb()
        assert cache.get("redis_key") is None

        cache.disconnect()

        stats = cache.get_stats()
        print("Redis cache operations test completed:")
        print(f"  - Total operations: {stats.hits + stats.misses + stats.sets}")
        print(f"  - Hit rate: {stats.hit_rate:.2f}%")

    def test_cache_eviction_policies(self, cache_system):
        """测试缓存驱逐策略"""
        # 测试LRU策略
        lru_cache = MockMemoryCache(max_size=3, policy=CachePolicy.LRU)

        # 填满缓存
        lru_cache.set("key1", "value1")
        lru_cache.set("key2", "value2")
        lru_cache.set("key3", "value3")

        # 访问key1，使其成为最近使用的
        lru_cache.get("key1")

        # 添加新键，应该驱逐key2（最少最近使用的）
        lru_cache.set("key4", "value4")

        assert lru_cache.get("key1") == "value1"  # 应该存在
        assert lru_cache.get("key2") is None  # 应该被驱逐
        assert lru_cache.get("key3") == "value3"  # 应该存在
        assert lru_cache.get("key4") == "value4"  # 应该存在

        # 测试LFU策略
        lfu_cache = MockMemoryCache(max_size=3, policy=CachePolicy.LFU)

        lfu_cache.set("key1", "value1")
        lfu_cache.set("key2", "value2")
        lfu_cache.set("key3", "value3")

        # 多次访问key1
        for _ in range(5):
            lfu_cache.get("key1")

        # 访问key2一次
        lfu_cache.get("key2")

        # 添加新键，应该驱逐key3（访问频率最低）
        lfu_cache.set("key4", "value4")

        assert lfu_cache.get("key1") == "value1"  # 高频访问，应该存在
        assert lfu_cache.get("key2") == "value2"  # 有访问，应该存在
        assert lfu_cache.get("key3") is None  # 无访问，应该被驱逐
        assert lfu_cache.get("key4") == "value4"  # 新添加，应该存在

        print("Cache eviction policies test completed:")
        print(f"  - LRU evictions: {lru_cache.get_stats().evictions}")
        print(f"  - LFU evictions: {lfu_cache.get_stats().evictions}")

    def test_multi_level_cache_operations(self, cache_system):
        """测试多级缓存操作"""
        cache = cache_system["multi_level_cache"]

        # 设置数据到所有级别
        assert cache.set("multi_key", "multi_value") is True

        # 从L1获取（应该命中）
        value = cache.get("multi_key")
        assert value == "multi_value"

        # 清空L1缓存，测试L2命中
        cache.l1_cache.clear()
        value = cache.get("multi_key")
        assert value == "multi_value"

        # 验证数据被提升到L1
        assert cache.l1_cache.get("multi_key") == "multi_value"

        # 测试删除
        assert cache.delete("multi_key") is True
        assert cache.get("multi_key") is None

        # 测试模式失效
        cache.set("pattern_key1", "value1")
        cache.set("pattern_key2", "value2")
        cache.set("other_key", "other_value")

        invalidated = cache.invalidate_by_pattern("pattern_*")
        assert invalidated > 0
        assert cache.get("pattern_key1") is None
        assert cache.get("pattern_key2") is None
        assert cache.get("other_key") == "other_value"

        # 获取统计信息
        stats = cache.get_combined_stats()
        assert "l1_memory" in stats
        assert "l2_redis" in stats
        assert "l3_disk" in stats
        assert "combined" in stats

        print("Multi-level cache operations test completed:")
        print(f"  - L1 hits: {stats['l1_memory'].hits}")
        print(f"  - L2 hits: {stats['l2_redis'].hits}")
        print(f"  - L3 hits: {stats['l3_disk'].hits}")
        print(f"  - Combined hit rate: {stats['combined'].hit_rate:.2f}%")

    def test_cache_tags_and_invalidation(self, cache_system):
        """测试缓存标签和失效机制"""
        cache = cache_system["memory_cache"]

        # 设置带标签的缓存项
        cache.set("user:1", {"name": "Alice"}, tags=["user", "profile"])
        cache.set("user:2", {"name": "Bob"}, tags=["user", "profile"])
        cache.set("post:1", {"title": "Hello"}, tags=["post", "content"])
        cache.set("post:2", {"title": "World"}, tags=["post", "content"])
        cache.set("config:1", {"theme": "dark"}, tags=["config"])

        # 验证数据存在
        assert cache.get("user:1") is not None
        assert cache.get("post:1") is not None
        assert cache.get("config:1") is not None

        # 根据标签失效用户相关缓存
        invalidated = cache.invalidate_by_tags(["user"])
        assert invalidated == 2

        # 验证用户缓存被清除，其他缓存保留
        assert cache.get("user:1") is None
        assert cache.get("user:2") is None
        assert cache.get("post:1") is not None
        assert cache.get("config:1") is not None

        # 根据多个标签失效
        invalidated = cache.invalidate_by_tags(["post", "config"])
        assert invalidated == 3  # 2个post + 1个config

        # 验证所有缓存都被清除
        assert cache.get("post:1") is None
        assert cache.get("post:2") is None
        assert cache.get("config:1") is None

        print("Cache tags and invalidation test completed:")
        print(f"  - Total invalidations: {invalidated}")


class TestCacheStorageIntegration:
    """缓存和存储管理集成测试"""

    @pytest.fixture
    def storage_system(self):
        """创建存储系统fixture"""
        return {
            "cache": MockMultiLevelCache(),
            "configs": {
                "redis": StorageConfig(
                    engine=StorageEngine.REDIS,
                    connection_string="redis://localhost:6379/0",
                    max_connections=20,
                    timeout=10.0,
                ),
                "mongodb": StorageConfig(
                    engine=StorageEngine.MONGODB,
                    connection_string="mongodb://localhost:27017/testdb",
                    max_connections=10,
                    batch_size=500,
                ),
            },
            "shard_config": ShardConfig(shard_count=4, hash_function="md5", replication_factor=2),
        }

    def test_cache_consistency_across_levels(self, storage_system):
        """测试多级缓存一致性"""
        cache = storage_system["cache"]

        # 设置初始数据
        test_data = {
            "user:123": {"name": "Alice", "email": "alice@example.com"},
            "user:456": {"name": "Bob", "email": "bob@example.com"},
            "config:app": {"theme": "dark", "language": "en"},
        }

        for key, value in test_data.items():
            cache.set(key, value)

        # 验证所有级别都有数据
        for key in test_data.keys():
            assert cache.l1_cache.get(key) is not None
            assert cache.l2_cache.get(key) is not None
            assert cache.l3_cache.get(key) is not None

        # 模拟L1缓存失效
        cache.l1_cache.clear()

        # 从L2获取数据，应该自动提升到L1
        for key, expected_value in test_data.items():
            value = cache.get(key)
            assert value == expected_value
            assert cache.l1_cache.get(key) == expected_value

        # 更新数据，验证所有级别同步
        updated_data = {"name": "Alice Updated", "email": "alice.new@example.com"}
        cache.set("user:123", updated_data)

        # 验证所有级别都更新了
        assert cache.l1_cache.get("user:123") == updated_data
        assert cache.l2_cache.get("user:123") == updated_data
        assert cache.l3_cache.get("user:123") == updated_data

        # 删除数据，验证所有级别都删除
        cache.delete("user:123")
        assert cache.l1_cache.get("user:123") is None
        assert cache.l2_cache.get("user:123") is None
        assert cache.l3_cache.get("user:123") is None

        print("Cache consistency test completed successfully")

    def test_concurrent_cache_operations(self, storage_system):
        """测试并发缓存操作"""
        cache = storage_system["cache"]
        results = {"success": 0, "failure": 0}
        errors = []

        def cache_worker(worker_id: int, operation_count: int):
            """缓存工作线程"""
            try:
                for i in range(operation_count):
                    key = f"worker_{worker_id}_key_{i}"
                    value = f"worker_{worker_id}_value_{i}"

                    # 设置
                    if cache.set(key, value):
                        # 获取
                        retrieved = cache.get(key)
                        if retrieved == value:
                            results["success"] += 1
                        else:
                            results["failure"] += 1
                    else:
                        results["failure"] += 1

                    # 随机延迟
                    time.sleep(random.uniform(0.001, 0.005))

                    # 删除部分数据
                    if i % 3 == 0:
                        cache.delete(key)

            except Exception as e:
                errors.append(f"Worker {worker_id}: {str(e)}")
                results["failure"] += 1

        # 启动多个并发线程
        threads = []
        worker_count = 5
        operations_per_worker = 20

        start_time = time.time()

        for i in range(worker_count):
            thread = threading.Thread(target=cache_worker, args=(i, operations_per_worker))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        end_time = time.time()

        # 验证结果
        total_operations = results["success"] + results["failure"]
        success_rate = (results["success"] / total_operations) * 100 if total_operations > 0 else 0

        assert success_rate > 90, f"Success rate too low: {success_rate}%"
        assert len(errors) == 0, f"Errors occurred: {errors}"

        # 获取性能统计
        stats = cache.get_combined_stats()
        duration = end_time - start_time
        throughput = total_operations / duration

        print("Concurrent cache operations test completed:")
        print(f"  - Total operations: {total_operations}")
        print(f"  - Success rate: {success_rate:.2f}%")
        print(f"  - Duration: {duration:.2f}s")
        print(f"  - Throughput: {throughput:.2f} ops/sec")
        print(f"  - L1 hit rate: {stats['l1_memory'].hit_rate:.2f}%")
        print(f"  - L2 hit rate: {stats['l2_redis'].hit_rate:.2f}%")

    def test_cache_warming_and_preloading(self, storage_system):
        """测试缓存预热和预加载"""
        cache = storage_system["cache"]

        # 模拟数据源
        data_source = {
            f"product:{i}": {
                "id": i,
                "name": f"Product {i}",
                "price": round(random.uniform(10, 1000), 2),
                "category": random.choice(["electronics", "books", "clothing"]),
            }
            for i in range(1, 101)
        }

        # 预热缓存
        start_time = time.time()
        preloaded_count = 0

        for key, value in data_source.items():
            if cache.set(key, value):
                preloaded_count += 1

        preload_time = time.time() - start_time

        # 验证预热效果
        hit_count = 0
        miss_count = 0

        start_time = time.time()

        for key in data_source.keys():
            if cache.get(key) is not None:
                hit_count += 1
            else:
                miss_count += 1

        access_time = time.time() - start_time

        # 计算命中率
        hit_rate = (hit_count / (hit_count + miss_count)) * 100

        assert hit_rate > 95, f"Cache warming hit rate too low: {hit_rate}%"
        assert preloaded_count == len(data_source), (
            f"Not all data preloaded: {preloaded_count}/{len(data_source)}"
        )

        # 测试选择性预热（基于访问模式）
        popular_keys = [f"product:{i}" for i in range(1, 21)]  # 前20个产品

        # 清空缓存
        cache.l1_cache.clear()
        cache.l2_cache.flushdb()
        cache.l3_cache.clear()

        # 只预热热门数据
        for key in popular_keys:
            cache.set(key, data_source[key])

        # 验证热门数据命中率
        popular_hits = sum(1 for key in popular_keys if cache.get(key) is not None)
        popular_hit_rate = (popular_hits / len(popular_keys)) * 100

        assert popular_hit_rate == 100, f"Popular data hit rate: {popular_hit_rate}%"

        print("Cache warming and preloading test completed:")
        print(f"  - Preloaded items: {preloaded_count}")
        print(f"  - Preload time: {preload_time:.3f}s")
        print(f"  - Overall hit rate: {hit_rate:.2f}%")
        print(f"  - Access time: {access_time:.3f}s")
        print(f"  - Popular data hit rate: {popular_hit_rate:.2f}%")

    def test_storage_sharding_and_distribution(self, storage_system):
        """测试存储分片和分布"""
        shard_config = storage_system["shard_config"]

        # 模拟分片管理器
        class MockShardManager:
            def __init__(self, config: ShardConfig):
                self.config = config
                self.shards = {}
                self.hash_ring = {}  # 一致性哈希环
                self._init_shards()

            def _init_shards(self):
                """初始化分片"""
                for i in range(self.config.shard_count):
                    shard_id = f"shard_{i}"
                    self.shards[shard_id] = MockMemoryCache(max_size=200)

                    # 为每个分片创建虚拟节点
                    for j in range(self.config.virtual_nodes):
                        virtual_node = f"{shard_id}_vnode_{j}"
                        hash_value = self._hash(virtual_node)
                        self.hash_ring[hash_value] = shard_id

            def _hash(self, key: str) -> int:
                """计算哈希值"""
                if self.config.hash_function == "md5":
                    return int(hashlib.sha256(key.encode()).hexdigest(), 16)
                else:
                    return hash(key)

            def get_shard(self, key: str) -> str:
                """获取键对应的分片"""
                key_hash = self._hash(key)

                if self.config.consistent_hashing:
                    # 一致性哈希
                    sorted_hashes = sorted(self.hash_ring.keys())
                    for ring_hash in sorted_hashes:
                        if key_hash <= ring_hash:
                            return self.hash_ring[ring_hash]
                    return self.hash_ring[sorted_hashes[0]]  # 环形，回到开始
                else:
                    # 简单取模
                    shard_index = key_hash % self.config.shard_count
                    return f"shard_{shard_index}"

            def set(self, key: str, value: Any) -> bool:
                """设置值到对应分片"""
                shard_id = self.get_shard(key)
                return self.shards[shard_id].set(key, value)

            def get(self, key: str) -> Any | None:
                """从对应分片获取值"""
                shard_id = self.get_shard(key)
                return self.shards[shard_id].get(key)

            def delete(self, key: str) -> bool:
                """从对应分片删除值"""
                shard_id = self.get_shard(key)
                return self.shards[shard_id].delete(key)

            def get_shard_stats(self) -> dict[str, CacheStats]:
                """获取所有分片统计"""
                return {shard_id: cache.get_stats() for shard_id, cache in self.shards.items()}

        # 创建分片管理器
        shard_manager = MockShardManager(shard_config)

        # 测试数据分布
        test_keys = [f"key_{i}" for i in range(100)]
        shard_distribution = defaultdict(int)

        for key in test_keys:
            value = f"value_{key}"
            shard_manager.set(key, value)

            shard_id = shard_manager.get_shard(key)
            shard_distribution[shard_id] += 1

        # 验证数据分布均匀性
        expected_per_shard = len(test_keys) / shard_config.shard_count
        distribution_variance = 0

        for shard_id, count in shard_distribution.items():
            variance = abs(count - expected_per_shard) / expected_per_shard
            distribution_variance += variance

        avg_variance = distribution_variance / len(shard_distribution)

        # 分布应该相对均匀（方差小于30%）
        assert avg_variance < 0.3, f"Data distribution too uneven: {avg_variance:.2f}"

        # 验证数据访问
        access_success = 0
        for key in test_keys:
            expected_value = f"value_{key}"
            actual_value = shard_manager.get(key)
            if actual_value == expected_value:
                access_success += 1

        access_rate = (access_success / len(test_keys)) * 100
        assert access_rate == 100, f"Data access rate: {access_rate}%"

        # 测试分片删除
        delete_keys = test_keys[:20]
        delete_success = 0

        for key in delete_keys:
            if shard_manager.delete(key):
                delete_success += 1

        delete_rate = (delete_success / len(delete_keys)) * 100
        assert delete_rate == 100, f"Delete success rate: {delete_rate}%"

        # 验证删除后访问
        for key in delete_keys:
            assert shard_manager.get(key) is None, f"Key {key} should be deleted"

        # 获取分片统计
        shard_stats = shard_manager.get_shard_stats()

        print("Storage sharding and distribution test completed:")
        print(f"  - Total shards: {len(shard_stats)}")
        print(f"  - Data distribution variance: {avg_variance:.3f}")
        print(f"  - Access success rate: {access_rate:.2f}%")
        print(f"  - Delete success rate: {delete_rate:.2f}%")

        for shard_id, stats in shard_stats.items():
            print(f"  - {shard_id}: {stats.entry_count} entries, {stats.hits} hits")

    def test_cache_performance_under_load(self, storage_system):
        """测试缓存在负载下的性能"""
        cache = storage_system["cache"]

        # 性能测试配置
        test_duration = 5  # 秒
        thread_count = 10
        operations_per_thread = 100

        # 预填充一些数据
        for i in range(50):
            cache.set(f"preload_key_{i}", f"preload_value_{i}")

        # 性能统计
        performance_stats = {
            "operations": 0,
            "hits": 0,
            "misses": 0,
            "sets": 0,
            "deletes": 0,
            "errors": 0,
            "response_times": [],
        }

        stats_lock = threading.Lock()

        def performance_worker(worker_id: int):
            """性能测试工作线程"""
            local_stats = {
                "operations": 0,
                "hits": 0,
                "misses": 0,
                "sets": 0,
                "deletes": 0,
                "errors": 0,
                "response_times": [],
            }

            start_time = time.time()

            while time.time() - start_time < test_duration:
                try:
                    operation = random.choice(["get", "set", "delete"])
                    key = f"perf_key_{random.randint(1, 100)}"

                    op_start = time.time()

                    if operation == "get":
                        result = cache.get(key)
                        if result is not None:
                            local_stats["hits"] += 1
                        else:
                            local_stats["misses"] += 1

                    elif operation == "set":
                        value = f"perf_value_{worker_id}_{local_stats['operations']}"
                        cache.set(key, value)
                        local_stats["sets"] += 1

                    elif operation == "delete":
                        cache.delete(key)
                        local_stats["deletes"] += 1

                    op_time = time.time() - op_start
                    local_stats["response_times"].append(op_time)
                    local_stats["operations"] += 1

                    # 随机短暂休息
                    if random.random() < 0.1:
                        time.sleep(0.001)

                except Exception:
                    local_stats["errors"] += 1

            # 合并统计
            with stats_lock:
                for key, value in local_stats.items():
                    if key == "response_times":
                        performance_stats[key].extend(value)
                    else:
                        performance_stats[key] += value

        # 启动性能测试线程
        threads = []
        test_start_time = time.time()

        for i in range(thread_count):
            thread = threading.Thread(target=performance_worker, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        test_end_time = time.time()
        actual_duration = test_end_time - test_start_time

        # 计算性能指标
        total_ops = performance_stats["operations"]
        throughput = total_ops / actual_duration

        response_times = performance_stats["response_times"]
        avg_response_time = sum(response_times) / len(response_times) if response_times else 0

        # 计算百分位数
        sorted_times = sorted(response_times)
        p50 = sorted_times[int(len(sorted_times) * 0.5)] if sorted_times else 0
        p95 = sorted_times[int(len(sorted_times) * 0.95)] if sorted_times else 0
        p99 = sorted_times[int(len(sorted_times) * 0.99)] if sorted_times else 0

        hit_rate = (
            (performance_stats["hits"] / (performance_stats["hits"] + performance_stats["misses"]))
            * 100
            if (performance_stats["hits"] + performance_stats["misses"]) > 0
            else 0
        )
        error_rate = (performance_stats["errors"] / total_ops) * 100 if total_ops > 0 else 0

        # 性能断言
        assert throughput > 100, f"Throughput too low: {throughput:.2f} ops/sec"
        assert avg_response_time < 0.1, f"Average response time too high: {avg_response_time:.4f}s"
        assert error_rate < 1, f"Error rate too high: {error_rate:.2f}%"
        assert p95 < 0.05, f"95th percentile response time too high: {p95:.4f}s"

        # 获取缓存统计
        cache_stats = cache.get_combined_stats()

        print("Cache performance under load test completed:")
        print(f"  - Duration: {actual_duration:.2f}s")
        print(f"  - Total operations: {total_ops}")
        print(f"  - Throughput: {throughput:.2f} ops/sec")
        print(f"  - Hit rate: {hit_rate:.2f}%")
        print(f"  - Error rate: {error_rate:.2f}%")
        print(f"  - Avg response time: {avg_response_time * 1000:.2f}ms")
        print(f"  - P50 response time: {p50 * 1000:.2f}ms")
        print(f"  - P95 response time: {p95 * 1000:.2f}ms")
        print(f"  - P99 response time: {p99 * 1000:.2f}ms")
        print(f"  - L1 hit rate: {cache_stats['l1_memory'].hit_rate:.2f}%")
        print(f"  - L2 hit rate: {cache_stats['l2_redis'].hit_rate:.2f}%")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

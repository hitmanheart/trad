#!/usr/bin/env python3
"""
缓存和性能优化集成测试

测试缓存和性能优化的完整功能，包括：
- 多级缓存系统
- 缓存策略和淘汰算法
- 缓存一致性和同步
- 性能监控和优化
- 内存管理和垃圾回收
- 并发访问和线程安全
- 缓存预热和预加载
- 分布式缓存协调
"""

import asyncio
import gc
import hashlib
import json
import pickle
import random
import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

import psutil
import pytest


class CacheLevel(Enum):
    """缓存级别"""

    L1_MEMORY = "l1_memory"
    L2_DISK = "l2_disk"
    L3_DISTRIBUTED = "l3_distributed"
    L4_PERSISTENT = "l4_persistent"


class EvictionPolicy(Enum):
    """缓存淘汰策略"""

    LRU = "lru"  # Least Recently Used
    LFU = "lfu"  # Least Frequently Used
    FIFO = "fifo"  # First In First Out
    TTL = "ttl"  # Time To Live
    RANDOM = "random"
    ADAPTIVE = "adaptive"


class CacheStatus(Enum):
    """缓存状态"""

    HIT = "hit"
    MISS = "miss"
    EXPIRED = "expired"
    EVICTED = "evicted"
    ERROR = "error"


@dataclass
class CacheEntry:
    """缓存条目"""

    key: str
    value: Any
    created_at: datetime = field(default_factory=datetime.now)
    last_accessed: datetime = field(default_factory=datetime.now)
    access_count: int = 0
    ttl: timedelta | None = None
    size: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.size == 0:
            self.size = self._calculate_size()

    def _calculate_size(self) -> int:
        """计算条目大小"""
        try:
            return len(pickle.dumps(self.value))
        except Exception:
            return len(str(self.value).encode("utf-8"))

    def is_expired(self) -> bool:
        """检查是否过期"""
        if self.ttl is None:
            return False
        return datetime.now() > self.created_at + self.ttl

    def touch(self) -> None:
        """更新访问时间和计数"""
        self.last_accessed = datetime.now()
        self.access_count += 1


@dataclass
class CacheStats:
    """缓存统计"""

    hits: int = 0
    misses: int = 0
    evictions: int = 0
    expirations: int = 0
    errors: int = 0
    total_size: int = 0
    entry_count: int = 0

    @property
    def hit_ratio(self) -> float:
        """命中率"""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0

    @property
    def miss_ratio(self) -> float:
        """未命中率"""
        return 1.0 - self.hit_ratio


class CacheInterface(ABC):
    """缓存接口"""

    @abstractmethod
    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        pass

    @abstractmethod
    def set(self, key: str, value: Any, ttl: timedelta | None = None) -> bool:
        """设置缓存值"""
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存值"""
        pass

    @abstractmethod
    def clear(self) -> None:
        """清空缓存"""
        pass

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查键是否存在"""
        pass

    @abstractmethod
    def get_stats(self) -> CacheStats:
        """获取统计信息"""
        pass


class MockMemoryCache(CacheInterface):
    """模拟内存缓存"""

    def __init__(self, max_size: int = 1000, eviction_policy: EvictionPolicy = EvictionPolicy.LRU):
        self.max_size = max_size
        self.eviction_policy = eviction_policy
        self.entries: dict[str, CacheEntry] = {}
        self.access_order: OrderedDict = OrderedDict()  # For LRU
        self.frequency_counter: dict[str, int] = defaultdict(int)  # For LFU
        self.stats = CacheStats()
        self._lock = threading.RLock()
        self.size_limit_bytes = 100 * 1024 * 1024  # 100MB

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        with self._lock:
            if key not in self.entries:
                self.stats.misses += 1
                return None

            entry = self.entries[key]

            # 检查过期
            if entry.is_expired():
                self._remove_entry(key)
                self.stats.expirations += 1
                self.stats.misses += 1
                return None

            # 更新访问信息
            entry.touch()
            self._update_access_tracking(key)

            self.stats.hits += 1
            return entry.value

    def set(self, key: str, value: Any, ttl: timedelta | None = None) -> bool:
        """设置缓存值"""
        with self._lock:
            try:
                # 创建新条目
                entry = CacheEntry(key=key, value=value, ttl=ttl)

                # 检查大小限制
                if entry.size > self.size_limit_bytes:
                    return False

                # 如果键已存在，先删除旧条目
                if key in self.entries:
                    self._remove_entry(key)

                # 检查是否需要淘汰
                while (
                    len(self.entries) >= self.max_size
                    or self.stats.total_size + entry.size > self.size_limit_bytes
                ):
                    if not self._evict_one():
                        return False

                # 添加新条目
                self.entries[key] = entry
                self.stats.total_size += entry.size
                self.stats.entry_count += 1

                self._update_access_tracking(key)

                return True

            except Exception:
                self.stats.errors += 1
                return False

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        with self._lock:
            if key in self.entries:
                self._remove_entry(key)
                return True
            return False

    def clear(self) -> None:
        """清空缓存"""
        with self._lock:
            self.entries.clear()
            self.access_order.clear()
            self.frequency_counter.clear()
            self.stats.total_size = 0
            self.stats.entry_count = 0

    def exists(self, key: str) -> bool:
        """检查键是否存在"""
        with self._lock:
            if key not in self.entries:
                return False

            entry = self.entries[key]
            if entry.is_expired():
                self._remove_entry(key)
                return False

            return True

    def get_stats(self) -> CacheStats:
        """获取统计信息"""
        return self.stats

    def _remove_entry(self, key: str) -> None:
        """移除条目"""
        if key in self.entries:
            entry = self.entries[key]
            self.stats.total_size -= entry.size
            self.stats.entry_count -= 1

            del self.entries[key]

            if key in self.access_order:
                del self.access_order[key]

            if key in self.frequency_counter:
                del self.frequency_counter[key]

    def _update_access_tracking(self, key: str) -> None:
        """更新访问跟踪"""
        # LRU tracking
        if key in self.access_order:
            del self.access_order[key]
        self.access_order[key] = True

        # LFU tracking
        self.frequency_counter[key] += 1

    def _evict_one(self) -> bool:
        """淘汰一个条目"""
        if not self.entries:
            return False

        evict_key = None

        if self.eviction_policy == EvictionPolicy.LRU:
            evict_key = next(iter(self.access_order))
        elif self.eviction_policy == EvictionPolicy.LFU:
            evict_key = min(self.frequency_counter.keys(), key=lambda k: self.frequency_counter[k])
        elif self.eviction_policy == EvictionPolicy.FIFO:
            evict_key = min(self.entries.keys(), key=lambda k: self.entries[k].created_at)
        elif self.eviction_policy == EvictionPolicy.TTL:
            # 淘汰最快过期的
            candidates = [(k, e) for k, e in self.entries.items() if e.ttl is not None]
            if candidates:
                evict_key = min(candidates, key=lambda x: x[1].created_at + x[1].ttl)[0]
            else:
                evict_key = next(iter(self.entries))
        elif self.eviction_policy == EvictionPolicy.RANDOM:
            evict_key = random.choice(list(self.entries.keys()))

        if evict_key:
            self._remove_entry(evict_key)
            self.stats.evictions += 1
            return True

        return False

    def cleanup_expired(self) -> int:
        """清理过期条目"""
        with self._lock:
            expired_keys = []

            for key, entry in self.entries.items():
                if entry.is_expired():
                    expired_keys.append(key)

            for key in expired_keys:
                self._remove_entry(key)
                self.stats.expirations += 1

            return len(expired_keys)

    def get_memory_usage(self) -> dict[str, Any]:
        """获取内存使用情况"""
        return {
            "total_size_bytes": self.stats.total_size,
            "entry_count": self.stats.entry_count,
            "average_entry_size": self.stats.total_size / max(1, self.stats.entry_count),
            "memory_efficiency": self.stats.total_size / self.size_limit_bytes,
            "fragmentation_ratio": 0.0,  # 简化实现
        }


class MockDiskCache(CacheInterface):
    """模拟磁盘缓存"""

    def __init__(self, cache_dir: str, max_size_mb: int = 1000):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        self.max_size_bytes = max_size_mb * 1024 * 1024
        self.stats = CacheStats()
        self._lock = threading.RLock()
        self.index: dict[str, dict[str, Any]] = {}  # key -> metadata
        self._load_index()

    def _get_file_path(self, key: str) -> Path:
        """获取文件路径"""
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        return self.cache_dir / f"{key_hash}.cache"

    def _load_index(self) -> None:
        """加载索引"""
        index_file = self.cache_dir / "index.json"
        if index_file.exists():
            try:
                with open(index_file) as f:
                    self.index = json.load(f)
            except Exception:
                self.index = {}

    def _save_index(self) -> None:
        """保存索引"""
        index_file = self.cache_dir / "index.json"
        try:
            with open(index_file, "w") as f:
                json.dump(self.index, f)
        except Exception:
            pass

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        with self._lock:
            if key not in self.index:
                self.stats.misses += 1
                return None

            metadata = self.index[key]

            # 检查过期
            if metadata.get("ttl"):
                created_at = datetime.fromisoformat(metadata["created_at"])
                ttl_seconds = metadata["ttl"]
                if datetime.now() > created_at + timedelta(seconds=ttl_seconds):
                    self.delete(key)
                    self.stats.expirations += 1
                    self.stats.misses += 1
                    return None

            # 读取文件
            file_path = self._get_file_path(key)
            if not file_path.exists():
                del self.index[key]
                self.stats.misses += 1
                return None

            try:
                with open(file_path, "rb") as f:
                    value = pickle.load(f)

                # 更新访问信息
                metadata["last_accessed"] = datetime.now().isoformat()
                metadata["access_count"] = metadata.get("access_count", 0) + 1

                self.stats.hits += 1
                return value

            except Exception:
                self.stats.errors += 1
                return None

    def set(self, key: str, value: Any, ttl: timedelta | None = None) -> bool:
        """设置缓存值"""
        with self._lock:
            try:
                # 序列化值
                serialized_data = pickle.dumps(value)
                data_size = len(serialized_data)

                # 检查大小限制
                if data_size > self.max_size_bytes:
                    return False

                # 检查总大小限制
                current_size = sum(meta.get("size", 0) for meta in self.index.values())
                if current_size + data_size > self.max_size_bytes:
                    # 尝试清理空间
                    self._cleanup_space(data_size)

                # 写入文件
                file_path = self._get_file_path(key)
                with open(file_path, "wb") as f:
                    f.write(serialized_data)

                # 更新索引
                now = datetime.now()
                self.index[key] = {
                    "created_at": now.isoformat(),
                    "last_accessed": now.isoformat(),
                    "access_count": 1,
                    "size": data_size,
                    "ttl": ttl.total_seconds() if ttl else None,
                }

                self._save_index()

                self.stats.total_size += data_size
                self.stats.entry_count += 1

                return True

            except Exception:
                self.stats.errors += 1
                return False

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        with self._lock:
            if key not in self.index:
                return False

            try:
                # 删除文件
                file_path = self._get_file_path(key)
                if file_path.exists():
                    file_path.unlink()

                # 更新统计
                metadata = self.index[key]
                self.stats.total_size -= metadata.get("size", 0)
                self.stats.entry_count -= 1

                # 删除索引
                del self.index[key]
                self._save_index()

                return True

            except Exception:
                self.stats.errors += 1
                return False

    def clear(self) -> None:
        """清空缓存"""
        with self._lock:
            # 删除所有缓存文件
            for file_path in self.cache_dir.glob("*.cache"):
                try:
                    file_path.unlink()
                except Exception:
                    pass

            # 清空索引
            self.index.clear()
            self._save_index()

            # 重置统计
            self.stats.total_size = 0
            self.stats.entry_count = 0

    def exists(self, key: str) -> bool:
        """检查键是否存在"""
        with self._lock:
            if key not in self.index:
                return False

            # 检查文件是否存在
            file_path = self._get_file_path(key)
            if not file_path.exists():
                del self.index[key]
                return False

            # 检查过期
            metadata = self.index[key]
            if metadata.get("ttl"):
                created_at = datetime.fromisoformat(metadata["created_at"])
                ttl_seconds = metadata["ttl"]
                if datetime.now() > created_at + timedelta(seconds=ttl_seconds):
                    self.delete(key)
                    return False

            return True

    def get_stats(self) -> CacheStats:
        """获取统计信息"""
        return self.stats

    def _cleanup_space(self, needed_space: int) -> None:
        """清理空间"""
        # 按最后访问时间排序，删除最旧的条目
        sorted_keys = sorted(
            self.index.keys(), key=lambda k: self.index[k].get("last_accessed", "1970-01-01")
        )

        freed_space = 0
        for key in sorted_keys:
            if freed_space >= needed_space:
                break

            metadata = self.index[key]
            freed_space += metadata.get("size", 0)
            self.delete(key)
            self.stats.evictions += 1


class MockMultiLevelCache:
    """模拟多级缓存"""

    def __init__(self, cache_dir: str = None):
        # L1: 内存缓存 (最快)
        self.l1_cache = MockMemoryCache(max_size=1000, eviction_policy=EvictionPolicy.LRU)

        # L2: 磁盘缓存 (中等速度)
        if cache_dir:
            self.l2_cache = MockDiskCache(cache_dir, max_size_mb=100)
        else:
            self.l2_cache = None

        # L3: 分布式缓存 (模拟)
        self.l3_cache = MockMemoryCache(max_size=10000, eviction_policy=EvictionPolicy.LFU)

        self.stats = {
            "l1_hits": 0,
            "l2_hits": 0,
            "l3_hits": 0,
            "total_misses": 0,
            "promotions": 0,
            "demotions": 0,
        }

        self._lock = threading.RLock()

    def get(self, key: str) -> Any | None:
        """多级缓存获取"""
        with self._lock:
            # L1 缓存查找
            value = self.l1_cache.get(key)
            if value is not None:
                self.stats["l1_hits"] += 1
                return value

            # L2 缓存查找
            if self.l2_cache:
                value = self.l2_cache.get(key)
                if value is not None:
                    self.stats["l2_hits"] += 1
                    # 提升到L1
                    self.l1_cache.set(key, value)
                    self.stats["promotions"] += 1
                    return value

            # L3 缓存查找
            value = self.l3_cache.get(key)
            if value is not None:
                self.stats["l3_hits"] += 1
                # 提升到L1和L2
                self.l1_cache.set(key, value)
                if self.l2_cache:
                    self.l2_cache.set(key, value)
                self.stats["promotions"] += 2
                return value

            self.stats["total_misses"] += 1
            return None

    def set(self, key: str, value: Any, ttl: timedelta | None = None) -> bool:
        """多级缓存设置"""
        with self._lock:
            success = True

            # 设置到所有级别
            if not self.l1_cache.set(key, value, ttl):
                success = False

            if self.l2_cache and not self.l2_cache.set(key, value, ttl):
                success = False

            if not self.l3_cache.set(key, value, ttl):
                success = False

            return success

    def delete(self, key: str) -> bool:
        """多级缓存删除"""
        with self._lock:
            results = []

            results.append(self.l1_cache.delete(key))

            if self.l2_cache:
                results.append(self.l2_cache.delete(key))

            results.append(self.l3_cache.delete(key))

            return any(results)

    def get_combined_stats(self) -> dict[str, Any]:
        """获取综合统计"""
        l1_stats = self.l1_cache.get_stats()
        l2_stats = self.l2_cache.get_stats() if self.l2_cache else CacheStats()
        l3_stats = self.l3_cache.get_stats()

        total_hits = self.stats["l1_hits"] + self.stats["l2_hits"] + self.stats["l3_hits"]
        total_requests = total_hits + self.stats["total_misses"]

        return {
            "overall_hit_ratio": total_hits / max(1, total_requests),
            "l1_hit_ratio": self.stats["l1_hits"] / max(1, total_requests),
            "l2_hit_ratio": self.stats["l2_hits"] / max(1, total_requests),
            "l3_hit_ratio": self.stats["l3_hits"] / max(1, total_requests),
            "miss_ratio": self.stats["total_misses"] / max(1, total_requests),
            "promotions": self.stats["promotions"],
            "demotions": self.stats["demotions"],
            "l1_stats": l1_stats,
            "l2_stats": l2_stats,
            "l3_stats": l3_stats,
        }


class MockCachePerformanceMonitor:
    """模拟缓存性能监控器"""

    def __init__(self):
        self.metrics: dict[str, list[float]] = defaultdict(list)
        self.thresholds = {
            "hit_ratio_min": 0.8,
            "response_time_max": 0.1,  # 100ms
            "memory_usage_max": 0.9,
            "error_rate_max": 0.01,
        }
        self.alerts: list[dict[str, Any]] = []
        self._lock = threading.RLock()

    def record_metric(self, name: str, value: float) -> None:
        """记录指标"""
        with self._lock:
            self.metrics[name].append(value)

            # 保持最近1000个数据点
            if len(self.metrics[name]) > 1000:
                self.metrics[name] = self.metrics[name][-1000:]

            # 检查阈值
            self._check_thresholds(name, value)

    def _check_thresholds(self, metric_name: str, value: float) -> None:
        """检查阈值"""
        alert_triggered = False

        if metric_name == "hit_ratio" and value < self.thresholds["hit_ratio_min"]:
            alert_triggered = True
            message = f"Hit ratio {value:.2f} below threshold {self.thresholds['hit_ratio_min']}"

        elif metric_name == "response_time" and value > self.thresholds["response_time_max"]:
            alert_triggered = True
            message = f"Response time {value:.3f}s above threshold {self.thresholds['response_time_max']}s"

        elif metric_name == "memory_usage" and value > self.thresholds["memory_usage_max"]:
            alert_triggered = True
            message = (
                f"Memory usage {value:.2f} above threshold {self.thresholds['memory_usage_max']}"
            )

        elif metric_name == "error_rate" and value > self.thresholds["error_rate_max"]:
            alert_triggered = True
            message = f"Error rate {value:.3f} above threshold {self.thresholds['error_rate_max']}"

        if alert_triggered:
            alert = {
                "timestamp": datetime.now(),
                "metric": metric_name,
                "value": value,
                "message": message,
                "severity": "warning"
                if value < self.thresholds.get(f"{metric_name}_critical", float("inf"))
                else "critical",
            }
            self.alerts.append(alert)

    def get_metrics_summary(self, metric_name: str) -> dict[str, float]:
        """获取指标摘要"""
        with self._lock:
            if metric_name not in self.metrics or not self.metrics[metric_name]:
                return {}

            values = self.metrics[metric_name]
            return {
                "count": len(values),
                "min": min(values),
                "max": max(values),
                "avg": sum(values) / len(values),
                "latest": values[-1] if values else 0,
            }

    def get_recent_alerts(self, limit: int = 10) -> list[dict[str, Any]]:
        """获取最近的告警"""
        with self._lock:
            return self.alerts[-limit:] if self.alerts else []

    def clear_alerts(self) -> None:
        """清除告警"""
        with self._lock:
            self.alerts.clear()


class MockCachePreloader:
    """模拟缓存预加载器"""

    def __init__(self, cache: CacheInterface):
        self.cache = cache
        self.preload_strategies: dict[str, Callable] = {}
        self.preload_stats = {"total_preloaded": 0, "preload_time": 0.0, "preload_errors": 0}
        self._lock = threading.RLock()

    def register_strategy(self, name: str, strategy: Callable) -> None:
        """注册预加载策略"""
        self.preload_strategies[name] = strategy

    def preload_data(self, strategy_name: str, **kwargs) -> dict[str, Any]:
        """预加载数据"""
        if strategy_name not in self.preload_strategies:
            return {"success": False, "error": "Strategy not found"}

        start_time = time.time()

        try:
            strategy = self.preload_strategies[strategy_name]
            data_items = strategy(**kwargs)

            loaded_count = 0
            for key, value in data_items.items():
                if self.cache.set(key, value):
                    loaded_count += 1
                else:
                    self.preload_stats["preload_errors"] += 1

            elapsed_time = time.time() - start_time

            with self._lock:
                self.preload_stats["total_preloaded"] += loaded_count
                self.preload_stats["preload_time"] += elapsed_time

            return {
                "success": True,
                "loaded_count": loaded_count,
                "elapsed_time": elapsed_time,
                "items_per_second": loaded_count / elapsed_time if elapsed_time > 0 else 0,
            }

        except Exception as e:
            self.preload_stats["preload_errors"] += 1
            return {"success": False, "error": str(e)}

    def get_preload_stats(self) -> dict[str, Any]:
        """获取预加载统计"""
        with self._lock:
            return self.preload_stats.copy()


class TestCachePerformance:
    """缓存性能测试"""

    @pytest.fixture
    def memory_cache(self):
        return MockMemoryCache(max_size=1000)

    @pytest.fixture
    def disk_cache(self, tmp_path):
        return MockDiskCache(str(tmp_path), max_size_mb=10)

    @pytest.fixture
    def multi_level_cache(self, tmp_path):
        return MockMultiLevelCache(str(tmp_path))

    def test_basic_cache_operations(self, memory_cache):
        """测试基本缓存操作"""
        # 设置缓存
        assert memory_cache.set("key1", "value1") is True
        assert memory_cache.set("key2", {"data": "complex_value"}) is True
        assert memory_cache.set("key3", [1, 2, 3, 4, 5]) is True

        # 获取缓存
        assert memory_cache.get("key1") == "value1"
        assert memory_cache.get("key2") == {"data": "complex_value"}
        assert memory_cache.get("key3") == [1, 2, 3, 4, 5]
        assert memory_cache.get("nonexistent") is None

        # 检查存在性
        assert memory_cache.exists("key1") is True
        assert memory_cache.exists("nonexistent") is False

        # 删除缓存
        assert memory_cache.delete("key1") is True
        assert memory_cache.exists("key1") is False
        assert memory_cache.delete("nonexistent") is False

        # 清空缓存
        memory_cache.clear()
        assert memory_cache.exists("key2") is False
        assert memory_cache.exists("key3") is False

    def test_cache_ttl_expiration(self, memory_cache):
        """测试缓存TTL过期"""
        # 设置短TTL的缓存
        ttl = timedelta(milliseconds=100)
        assert memory_cache.set("temp_key", "temp_value", ttl=ttl) is True

        # 立即获取应该成功
        assert memory_cache.get("temp_key") == "temp_value"
        assert memory_cache.exists("temp_key") is True

        # 等待过期
        time.sleep(0.15)

        # 过期后获取应该失败
        assert memory_cache.get("temp_key") is None
        assert memory_cache.exists("temp_key") is False

        # 验证统计信息
        stats = memory_cache.get_stats()
        assert stats.expirations > 0

    def test_cache_eviction_policies(self):
        """测试缓存淘汰策略"""
        # LRU测试
        lru_cache = MockMemoryCache(max_size=3, eviction_policy=EvictionPolicy.LRU)

        # 填满缓存
        lru_cache.set("a", "value_a")
        lru_cache.set("b", "value_b")
        lru_cache.set("c", "value_c")

        # 访问a，使其成为最近使用
        lru_cache.get("a")

        # 添加新项，应该淘汰b（最少最近使用）
        lru_cache.set("d", "value_d")

        assert lru_cache.exists("a") is True
        assert lru_cache.exists("b") is False  # 被淘汰
        assert lru_cache.exists("c") is True
        assert lru_cache.exists("d") is True

        # LFU测试
        lfu_cache = MockMemoryCache(max_size=3, eviction_policy=EvictionPolicy.LFU)

        lfu_cache.set("x", "value_x")
        lfu_cache.set("y", "value_y")
        lfu_cache.set("z", "value_z")

        # 多次访问x和y
        for _ in range(5):
            lfu_cache.get("x")
        for _ in range(3):
            lfu_cache.get("y")

        # z只被访问一次（设置时），应该被淘汰
        lfu_cache.set("w", "value_w")

        assert lfu_cache.exists("x") is True
        assert lfu_cache.exists("y") is True
        assert lfu_cache.exists("z") is False  # 被淘汰
        assert lfu_cache.exists("w") is True

    def test_cache_size_limits(self, memory_cache):
        """测试缓存大小限制"""
        # 测试条目数量限制
        max_size = memory_cache.max_size

        # 添加超过限制的条目
        for i in range(max_size + 100):
            memory_cache.set(f"key_{i}", f"value_{i}")

        # 验证缓存大小不超过限制
        stats = memory_cache.get_stats()
        assert stats.entry_count <= max_size
        assert stats.evictions > 0

        # 测试内存大小限制
        large_value = "x" * (10 * 1024 * 1024)  # 10MB

        # 尝试设置超大值
        result = memory_cache.set("large_key", large_value)

        # 应该被拒绝或触发大量淘汰
        if result:
            # 如果接受了，检查是否触发了淘汰
            stats_after = memory_cache.get_stats()
            assert stats_after.evictions > stats.evictions

    def test_concurrent_cache_access(self, memory_cache):
        """测试并发缓存访问"""
        num_threads = 10
        operations_per_thread = 100

        def worker(thread_id: int):
            for i in range(operations_per_thread):
                key = f"thread_{thread_id}_key_{i}"
                value = f"thread_{thread_id}_value_{i}"

                # 设置
                memory_cache.set(key, value)

                # 获取
                retrieved = memory_cache.get(key)
                assert retrieved == value or retrieved is None  # 可能被淘汰

                # 随机删除一些
                if i % 10 == 0:
                    memory_cache.delete(key)

        # 启动多个线程
        threads = []
        for i in range(num_threads):
            thread = threading.Thread(target=worker, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证缓存仍然可用
        memory_cache.set("test_after_concurrent", "test_value")
        assert memory_cache.get("test_after_concurrent") == "test_value"

        # 检查统计信息
        stats = memory_cache.get_stats()
        assert stats.hits > 0
        assert stats.misses >= 0

    def test_multi_level_cache_hierarchy(self, multi_level_cache):
        """测试多级缓存层次结构"""
        cache = multi_level_cache

        # 设置数据
        cache.set("test_key", "test_value")

        # 第一次获取，应该从L1命中
        value = cache.get("test_key")
        assert value == "test_value"
        assert cache.stats["l1_hits"] == 1

        # 清空L1缓存，模拟L1缓存失效
        cache.l1_cache.clear()

        # 再次获取，应该从L2或L3命中并提升到L1
        value = cache.get("test_key")
        assert value == "test_value"
        assert cache.stats["l2_hits"] > 0 or cache.stats["l3_hits"] > 0
        assert cache.stats["promotions"] > 0

        # 验证数据已提升到L1
        assert cache.l1_cache.exists("test_key")

    def test_cache_performance_monitoring(self, memory_cache):
        """测试缓存性能监控"""
        monitor = MockCachePerformanceMonitor()

        # 模拟缓存操作并记录指标
        start_time = time.time()

        for i in range(100):
            key = f"perf_key_{i}"
            value = f"perf_value_{i}"

            # 记录操作时间
            op_start = time.time()
            memory_cache.set(key, value)
            retrieved = memory_cache.get(key)
            op_time = time.time() - op_start

            monitor.record_metric("response_time", op_time)

            # 记录命中率
            stats = memory_cache.get_stats()
            if stats.hits + stats.misses > 0:
                hit_ratio = stats.hits / (stats.hits + stats.misses)
                monitor.record_metric("hit_ratio", hit_ratio)

        # 获取性能摘要
        response_time_summary = monitor.get_metrics_summary("response_time")
        hit_ratio_summary = monitor.get_metrics_summary("hit_ratio")

        assert response_time_summary["count"] == 100
        assert response_time_summary["avg"] > 0
        assert hit_ratio_summary["count"] > 0

        # 测试告警功能
        # 记录一个超过阈值的响应时间
        monitor.record_metric("response_time", 0.2)  # 200ms，超过100ms阈值

        alerts = monitor.get_recent_alerts()
        assert len(alerts) > 0
        assert any("response_time" in alert["message"] for alert in alerts)

    def test_cache_preloading(self, memory_cache):
        """测试缓存预加载"""
        preloader = MockCachePreloader(memory_cache)

        # 注册预加载策略
        def sample_strategy(count=10, prefix="preload"):
            return {f"{prefix}_key_{i}": f"{prefix}_value_{i}" for i in range(count)}

        preloader.register_strategy("sample", sample_strategy)

        # 执行预加载
        result = preloader.preload_data("sample", count=50, prefix="test")

        assert result["success"] is True
        assert result["loaded_count"] == 50
        assert result["elapsed_time"] > 0
        assert result["items_per_second"] > 0

        # 验证数据已加载到缓存
        for i in range(50):
            key = f"test_key_{i}"
            assert memory_cache.exists(key)
            assert memory_cache.get(key) == f"test_value_{i}"

        # 检查预加载统计
        stats = preloader.get_preload_stats()
        assert stats["total_preloaded"] == 50
        assert stats["preload_time"] > 0
        assert stats["preload_errors"] == 0

    @pytest.mark.asyncio
    async def test_async_cache_operations(self, memory_cache):
        """测试异步缓存操作"""

        async def async_cache_worker(worker_id: int, operations: int):
            results = []

            for i in range(operations):
                key = f"async_worker_{worker_id}_key_{i}"
                value = f"async_worker_{worker_id}_value_{i}"

                # 模拟异步操作
                await asyncio.sleep(0.001)  # 1ms延迟

                # 缓存操作
                memory_cache.set(key, value)
                retrieved = memory_cache.get(key)

                results.append((key, retrieved == value))

            return results

        # 启动多个异步工作器
        tasks = []
        for i in range(5):
            task = asyncio.create_task(async_cache_worker(i, 20))
            tasks.append(task)

        # 等待所有任务完成
        results = await asyncio.gather(*tasks)

        # 验证结果
        total_operations = 0
        successful_operations = 0

        for worker_results in results:
            for key, success in worker_results:
                total_operations += 1
                if success:
                    successful_operations += 1

        # 大部分操作应该成功（考虑到可能的淘汰）
        success_rate = successful_operations / total_operations
        assert success_rate > 0.5  # 至少50%成功率

    def test_memory_usage_optimization(self, memory_cache):
        """测试内存使用优化"""
        # 记录初始内存使用
        initial_memory = psutil.Process().memory_info().rss

        # 添加大量数据
        large_data_size = 1000
        for i in range(large_data_size):
            # 创建不同大小的数据
            data_size = (i % 10 + 1) * 100  # 100-1000字符
            value = "x" * data_size
            memory_cache.set(f"large_key_{i}", value)

        # 检查内存使用情况
        memory_usage = memory_cache.get_memory_usage()

        assert memory_usage["entry_count"] > 0
        assert memory_usage["total_size_bytes"] > 0
        assert memory_usage["average_entry_size"] > 0
        assert 0 <= memory_usage["memory_efficiency"] <= 1

        # 清理过期条目
        expired_count = memory_cache.cleanup_expired()

        # 清空缓存
        memory_cache.clear()

        # 强制垃圾回收
        gc.collect()

        # 验证内存使用情况
        final_memory_usage = memory_cache.get_memory_usage()
        assert final_memory_usage["entry_count"] == 0
        assert final_memory_usage["total_size_bytes"] == 0

    def test_cache_consistency_under_load(self, memory_cache):
        """测试高负载下的缓存一致性"""
        consistency_errors = []

        def consistency_worker(worker_id: int):
            try:
                for i in range(100):
                    key = f"consistency_key_{i % 10}"  # 使用重复的键
                    value = f"worker_{worker_id}_iteration_{i}"

                    # 设置值
                    memory_cache.set(key, value)

                    # 立即读取
                    retrieved = memory_cache.get(key)

                    # 检查一致性（考虑到并发修改）
                    if retrieved is not None and not isinstance(retrieved, str):
                        consistency_errors.append(f"Type error: {type(retrieved)}")

                    # 短暂延迟
                    time.sleep(0.001)

            except Exception as e:
                consistency_errors.append(f"Worker {worker_id} error: {e}")

        # 启动多个并发工作器
        threads = []
        for i in range(10):
            thread = threading.Thread(target=consistency_worker, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证一致性
        assert len(consistency_errors) == 0, f"Consistency errors: {consistency_errors}"

        # 验证最终状态
        stats = memory_cache.get_stats()
        assert stats.errors == 0


class TestCacheIntegration:
    """缓存集成测试"""

    @pytest.fixture
    def integration_setup(self, tmp_path):
        """集成测试设置"""
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()

        multi_cache = MockMultiLevelCache(str(cache_dir))
        monitor = MockCachePerformanceMonitor()
        preloader = MockCachePreloader(multi_cache.l1_cache)

        return {
            "cache": multi_cache,
            "monitor": monitor,
            "preloader": preloader,
            "cache_dir": cache_dir,
        }

    def test_end_to_end_cache_workflow(self, integration_setup):
        """测试端到端缓存工作流"""
        cache = integration_setup["cache"]
        monitor = integration_setup["monitor"]
        preloader = integration_setup["preloader"]

        # 1. 预加载数据
        def preload_strategy(count=100):
            return {
                f"preload_key_{i}": {"id": i, "data": f"preloaded_data_{i}"} for i in range(count)
            }

        preloader.register_strategy("initial_load", preload_strategy)
        preload_result = preloader.preload_data("initial_load", count=50)

        assert preload_result["success"] is True
        assert preload_result["loaded_count"] == 50

        # 2. 模拟应用程序访问模式
        access_patterns = [
            # 热点数据（频繁访问）
            [(f"preload_key_{i}", 10) for i in range(10)],
            # 温数据（中等访问）
            [(f"preload_key_{i}", 3) for i in range(10, 30)],
            # 冷数据（偶尔访问）
            [(f"preload_key_{i}", 1) for i in range(30, 50)],
        ]

        total_operations = 0
        start_time = time.time()

        for pattern_group in access_patterns:
            for key, access_count in pattern_group:
                for _ in range(access_count):
                    op_start = time.time()
                    value = cache.get(key)
                    op_time = time.time() - op_start

                    monitor.record_metric("response_time", op_time)
                    total_operations += 1

                    assert value is not None

        total_time = time.time() - start_time

        # 3. 分析性能指标
        response_time_summary = monitor.get_metrics_summary("response_time")
        cache_stats = cache.get_combined_stats()

        # 验证性能指标
        assert response_time_summary["avg"] < 0.01  # 平均响应时间小于10ms
        assert cache_stats["overall_hit_ratio"] > 0.9  # 整体命中率大于90%
        assert cache_stats["l1_hit_ratio"] > 0.7  # L1命中率大于70%（热点数据）

        # 4. 测试缓存层次效果
        # 清空L1缓存，测试L2/L3的效果
        cache.l1_cache.clear()

        # 访问之前的数据，应该从L2/L3命中
        l2_l3_hits_before = cache.stats["l2_hits"] + cache.stats["l3_hits"]

        for i in range(10):
            value = cache.get(f"preload_key_{i}")
            assert value is not None

        l2_l3_hits_after = cache.stats["l2_hits"] + cache.stats["l3_hits"]
        assert l2_l3_hits_after > l2_l3_hits_before

        # 5. 测试缓存一致性
        # 更新数据并验证所有层级的一致性
        test_key = "consistency_test_key"
        original_value = {"version": 1, "data": "original"}
        updated_value = {"version": 2, "data": "updated"}

        cache.set(test_key, original_value)
        assert cache.get(test_key) == original_value

        cache.set(test_key, updated_value)
        assert cache.get(test_key) == updated_value

        # 6. 性能压力测试
        def stress_worker(worker_id: int, operations: int):
            worker_stats = {"hits": 0, "misses": 0, "errors": 0}

            for i in range(operations):
                try:
                    key = f"stress_key_{worker_id}_{i % 100}"  # 重复使用键
                    value = f"stress_value_{worker_id}_{i}"

                    # 50%读，50%写
                    if i % 2 == 0:
                        cache.set(key, value)
                    else:
                        result = cache.get(key)
                        if result is not None:
                            worker_stats["hits"] += 1
                        else:
                            worker_stats["misses"] += 1

                except Exception:
                    worker_stats["errors"] += 1

            return worker_stats

        # 启动压力测试
        stress_threads = []
        stress_results = []

        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(stress_worker, i, 200) for i in range(5)]

            for future in as_completed(futures):
                stress_results.append(future.result())

        # 分析压力测试结果
        total_stress_hits = sum(r["hits"] for r in stress_results)
        total_stress_misses = sum(r["misses"] for r in stress_results)
        total_stress_errors = sum(r["errors"] for r in stress_results)

        assert total_stress_errors == 0  # 不应该有错误

        if total_stress_hits + total_stress_misses > 0:
            stress_hit_ratio = total_stress_hits / (total_stress_hits + total_stress_misses)
            assert stress_hit_ratio > 0.3  # 压力测试下至少30%命中率

        # 7. 最终统计验证
        final_stats = cache.get_combined_stats()
        preload_stats = preloader.get_preload_stats()

        assert final_stats["overall_hit_ratio"] > 0.5
        assert preload_stats["total_preloaded"] == 50
        assert preload_stats["preload_errors"] == 0

        print("\n=== 缓存集成测试结果 ===")
        print(f"总操作数: {total_operations}")
        print(f"总耗时: {total_time:.3f}s")
        print(f"平均响应时间: {response_time_summary['avg']:.6f}s")
        print(f"整体命中率: {final_stats['overall_hit_ratio']:.2%}")
        print(f"L1命中率: {final_stats['l1_hit_ratio']:.2%}")
        print(f"L2命中率: {final_stats['l2_hit_ratio']:.2%}")
        print(f"L3命中率: {final_stats['l3_hit_ratio']:.2%}")
        print(f"预加载数据: {preload_stats['total_preloaded']}")
        print(f"缓存提升: {final_stats['promotions']}")


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v", "--tb=short"])

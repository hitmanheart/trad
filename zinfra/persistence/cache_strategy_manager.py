"""统一缓存策略管理中心

整合系统中分散的缓存实现, 提供统一的缓存策略配置和管理.
消除各服务独立的TTL配置, 建立中心化的缓存治理机制.
"""

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Protocol, TypedDict, cast

from share.interfaces.i_cache_manager import CacheStats, ICacheManager


# 兼容策略名称：支持 Enum 或字符串输入
def _normalize_strategy_name(strategy: object) -> str:
    from enum import Enum

    if isinstance(strategy, Enum):
        return str(getattr(strategy, 'value', strategy.name))
    return str(strategy)

from zinfra.logging.log_config import get_logger


class CacheEntry(TypedDict):
    """统一缓存项结构。"""

    data: object
    timestamp: datetime
    ttl: int


class CacheLevel(Enum):
    """缓存级别枚举"""

    MEMORY_ONLY = "memory_only"  # 仅内存缓存
    DISK_ONLY = "disk_only"  # 仅磁盘缓存
    HYBRID = "hybrid"  # 混合缓存(内存+磁盘)
    DISTRIBUTED = "distributed"  # 分布式缓存(Redis等)


class CachePriority(Enum):
    """缓存优先级枚举"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class CacheStrategy:
    """缓存策略配置"""

    name: str
    ttl_seconds: int
    level: CacheLevel
    priority: CachePriority
    max_size: int | None = None
    eviction_policy: str = "lru"  # lru, lfu, fifo
    compression: bool = False
    serialization: str = "pickle"  # pickle, json, msgpack
    tags: list[str] = field(default_factory=list)
    description: str = ""

    def __post_init__(self) -> None:
        """验证配置参数"""
        if self.ttl_seconds <= 0:
            raise ValueError(f"TTL必须大于0: {self.ttl_seconds}")
        if self.max_size is not None and self.max_size <= 0:
            raise ValueError(f"最大大小必须大于0: {self.max_size}")


@dataclass
class CacheMetrics:
    """缓存指标统计"""

    strategy_name: str
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    memory_usage: int = 0
    disk_usage: int = 0
    last_access: datetime | None = None
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def hit_rate(self) -> float:
        """命中率"""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0

    @property
    def total_usage(self) -> int:
        """总使用量"""
        return self.memory_usage + self.disk_usage


class CacheStrategyManagerLike(Protocol):
    def get_cache_manager(self, strategy_name: str | object) -> "UnifiedCacheManager | None":
        ...

    def get_strategy(self, name: str) -> CacheStrategy | None:
        ...

    def list_strategies(self) -> list[str]:
        ...


class UnifiedCacheManager(ICacheManager):
    """统一缓存管理器实现
    实现ICacheManager接口, 提供统一的缓存操作
    """

    def __init__(self, strategy: CacheStrategy) -> None:
        self.strategy = strategy
        self.logger = get_logger(f"UnifiedCacheManager_{strategy.name}")
        self._lock = threading.RLock()

        # 内存缓存
        self.memory_cache: dict[str, CacheEntry] = {}

        # 磁盘缓存目录
        self.disk_cache_dir = Path(f"cache/{strategy.name}")

        # 键映射表（哈希键 -> 原始键）
        self._key_mapping: dict[str, str] = {}

        # 统计信息
        self.hit_count = 0
        self.miss_count = 0

        # 确保磁盘缓存目录存在
        self._ensure_disk_cache_dir()

    def get(self, key: str, default: object = None) -> object | None:
        """获取缓存数据"""
        with self._lock:
            # 检查内存缓存
            if key in self.memory_cache:
                entry = self.memory_cache[key]
                if not self._is_expired(entry):
                    self.hit_count += 1
                    return entry["data"]
                # 过期, 删除内存缓存
                del self.memory_cache[key]

            # 检查磁盘缓存(如果启用)
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_data = self._load_from_disk(key)
                if disk_data and not self._is_expired(disk_data):
                    # 加载到内存缓存
                    if self.strategy.level == CacheLevel.HYBRID:
                        self.memory_cache[key] = disk_data
                    self.hit_count += 1
                    return disk_data["data"]

            self.miss_count += 1
            return default

    def set(self, key: str, value: object, ttl: int | timedelta | None = None) -> bool:
        """设置缓存数据"""
        try:
            # 处理ttl参数
            ttl_seconds = None
            if ttl is not None:
                if isinstance(ttl, timedelta):
                    ttl_seconds = int(ttl.total_seconds())
                else:
                    ttl_seconds = ttl

            entry: CacheEntry = {
                "data": value,
                "timestamp": datetime.now(),
                "ttl": ttl_seconds or self.strategy.ttl_seconds,
            }

            with self._lock:
                # 内存缓存
                if self.strategy.level in [CacheLevel.MEMORY_ONLY, CacheLevel.HYBRID]:
                    self.memory_cache[key] = entry

                # 磁盘缓存
                if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                    hashed_key = self._hash_key(key)
                    self._key_mapping[hashed_key] = key  # 记录键映射
                    self._save_to_disk(key, entry)

            return True
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("设置缓存失败 %s: %s", key, e)
            return False

    def delete(self, key: str) -> bool:
        """删除缓存数据"""
        try:
            with self._lock:
                # 删除内存缓存
                if key in self.memory_cache:
                    del self.memory_cache[key]

                # 删除磁盘缓存
                if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                    hashed_key = self._hash_key(key)
                    if hashed_key in self._key_mapping:
                        del self._key_mapping[hashed_key]  # 删除键映射
                    self._remove_from_disk(key)

            return True
        except (RuntimeError, OSError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("删除缓存失败 %s: %s", key, e)
            return False

    def exists(self, key: str) -> bool:
        """检查缓存是否存在"""
        return self.get(key) is not None

    def clear(self, pattern: str | None = None) -> int:
        """清理缓存 - 返回清理的条目数"""
        try:
            with self._lock:
                initial_count = self.get_size()

                if pattern:
                    # 清理匹配模式的缓存
                    keys_to_remove = [k for k in self.memory_cache.keys() if pattern in k]
                    for key in keys_to_remove:
                        del self.memory_cache[key]
                        if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                            self._remove_from_disk(key)
                else:
                    # 清理所有缓存
                    self.memory_cache.clear()

                    # 清理键映射表
                    self._key_mapping.clear()

                    if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                        disk_files = list(self.disk_cache_dir.glob("*.json"))
                        for cache_file in disk_files:
                            cache_file.unlink(missing_ok=True)

                final_count = self.get_size()
                return initial_count - final_count
        except (RuntimeError, OSError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("清理缓存失败: %s", e)
            return 0

    def get_many(self, keys: list[str]) -> dict[str, object]:
        """批量获取缓存"""
        result: dict[str, object] = {}
        for key in keys:
            value = self.get(key)
            if value is not None:
                result[key] = value
        return result

    def set_many(self, mapping: dict[str, object], ttl: int | timedelta | None = None) -> bool:
        """批量设置缓存"""
        success = True
        for key, value in mapping.items():
            # 处理ttl参数
            ttl_seconds = None
            if ttl is not None:
                if isinstance(ttl, timedelta):
                    ttl_seconds = int(ttl.total_seconds())
                else:
                    ttl_seconds = ttl

            if not self.set(key, value, ttl_seconds):
                success = False
        return success

    def delete_many(self, keys: list[str]) -> int:
        """批量删除缓存"""
        count = 0
        for key in keys:
            if self.delete(key):
                count += 1
        return count

    def get_ttl(self, key: str) -> int | None:
        """获取缓存剩余过期时间"""
        with self._lock:
            # 检查内存缓存
            if key in self.memory_cache:
                entry = self.memory_cache[key]
                if not self._is_expired(entry):
                    remaining = entry["ttl"] - (datetime.now() - entry["timestamp"]).total_seconds()
                    return max(0, int(remaining))
                # 过期, 删除内存缓存
                del self.memory_cache[key]
                return None

            # 检查磁盘缓存
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_data = self._load_from_disk(key)
                if disk_data and not self._is_expired(disk_data):
                    time_diff = datetime.now() - disk_data["timestamp"]
                    remaining = disk_data["ttl"] - time_diff.total_seconds()
                    return max(0, int(remaining))

            return None

    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        """设置缓存过期时间"""
        # 简单实现：重新设置缓存项
        value = self.get(key)
        if value is not None:
            if isinstance(ttl, timedelta):
                ttl_seconds = int(ttl.total_seconds())
            else:
                ttl_seconds = ttl
            return self.set(key, value, ttl_seconds)
        return False

    def get_stats(self) -> dict[str, object]:
        """获取缓存统计信息"""
        with self._lock:
            # 计算命中率
            total_requests = self.hit_count + self.miss_count
            hit_rate = self.hit_count / total_requests if total_requests > 0 else 0.0

            # 计算磁盘条目数
            disk_entries = 0
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                disk_entries = len(list(self.disk_cache_dir.glob("*.json")))

            # 估算内存使用量（简单估算）
            memory_size = len(json.dumps(self.memory_cache, default=str))

            # 创建CacheStats对象
            stats = CacheStats(
                hits=self.hit_count,
                misses=self.miss_count,
                hit_rate=hit_rate,
                total_keys=len(self.memory_cache) + disk_entries,
                memory_usage=memory_size,
                evictions=0,  # 暂时设为0, 后续可以添加驱逐统计
            )

            return {
                "hits": stats.hits,
                "misses": stats.misses,
                "hit_rate": stats.hit_rate,
                "total_keys": stats.total_keys,
                "memory_usage": stats.memory_usage,
                "evictions": stats.evictions,
            }

    def get_keys(self) -> list[str]:
        """获取所有缓存键"""
        keys: set[str] = set()

        with self._lock:
            # 从内存缓存获取键
            if self.strategy.level in [CacheLevel.MEMORY_ONLY, CacheLevel.HYBRID]:
                keys.update(self.memory_cache.keys())

            # 从磁盘缓存获取键（通过键映射表）
            if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                keys.update(self._key_mapping.values())

        return list(keys)

    def get_size(self) -> int:
        """获取缓存大小"""
        with self._lock:
            # 使用键映射表获取唯一键的数量
            if self.strategy.level == CacheLevel.MEMORY_ONLY:
                return len(self.memory_cache)
            elif self.strategy.level == CacheLevel.DISK_ONLY:
                return len(self._key_mapping)
            else:  # HYBRID
                # 合并内存和磁盘的键，去重
                all_keys = set(self.memory_cache.keys())
                all_keys.update(self._key_mapping.values())
                return len(all_keys)

    def health_check(self) -> dict[str, object]:
        """健康检查"""
        try:
            stats = self.get_stats()
            return {
                "status": "healthy",
                "strategy": self.strategy.name,
                "total_keys": stats["total_keys"],
                "hit_rate": stats["hit_rate"],
                "memory_usage": stats["memory_usage"],
            }
        except (KeyError, TypeError, ValueError) as e:
            return {
                "status": "unhealthy",
                "error": str(e),
            }

    def clear_pattern(self, pattern: str) -> int:
        """根据模式清除缓存"""
        return self.clear(pattern)

    def _is_expired(self, entry: CacheEntry) -> bool:
        """检查缓存项是否过期"""
        timestamp = entry["timestamp"]
        ttl = entry["ttl"]
        return (datetime.now() - timestamp).total_seconds() > ttl

    def _ensure_disk_cache_dir(self) -> None:
        """确保磁盘缓存目录存在"""
        if self.strategy.level in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
            self.disk_cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _coerce_cache_entry(raw_entry: object) -> CacheEntry | None:
        if not isinstance(raw_entry, dict):
            return None

        timestamp_raw = raw_entry.get("timestamp")
        if isinstance(timestamp_raw, datetime):
            timestamp = timestamp_raw
        elif isinstance(timestamp_raw, str):
            try:
                timestamp = datetime.fromisoformat(timestamp_raw)
            except ValueError:
                return None
        else:
            return None

        ttl_raw = raw_entry.get("ttl")
        if isinstance(ttl_raw, bool) or not isinstance(ttl_raw, (int, float)):
            return None

        return {
            "data": raw_entry.get("data"),
            "timestamp": timestamp,
            "ttl": int(ttl_raw),
        }

    def _load_from_disk(self, key: str) -> CacheEntry | None:
        """从磁盘加载缓存项"""
        try:
            if self.strategy.level not in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                return None

            cache_file = self.disk_cache_dir / f"{self._hash_key(key)}.json"
            if cache_file.exists():
                with open(cache_file, encoding="utf-8") as f:
                    return self._coerce_cache_entry(json.load(f))
            return None
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            self.logger.error("从磁盘加载缓存失败 %s: %s", key, e)
            return None

    def _save_to_disk(self, key: str, entry: CacheEntry) -> bool:
        """保存缓存项到磁盘"""
        try:
            if self.strategy.level not in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                return False

            cache_file = self.disk_cache_dir / f"{self._hash_key(key)}.json"
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(entry, f, default=str, ensure_ascii=False)
            return True
        except (OSError, TypeError, ValueError) as e:
            self.logger.error("保存缓存到磁盘失败 %s: %s", key, e)
            return False

    def _remove_from_disk(self, key: str) -> bool:
        """从磁盘删除缓存项"""
        try:
            if self.strategy.level not in [CacheLevel.DISK_ONLY, CacheLevel.HYBRID]:
                return False

            cache_file = self.disk_cache_dir / f"{self._hash_key(key)}.json"
            if cache_file.exists():
                cache_file.unlink()
            return True
        except OSError as e:
            self.logger.error("从磁盘删除缓存失败 %s: %s", key, e)
            return False

    def _hash_key(self, key: str) -> str:
        """对键进行哈希以确保文件名安全"""
        return hashlib.md5(key.encode("utf-8")).hexdigest()


class CacheStrategyManager:
    """缓存策略管理器

    负责管理多个缓存策略和缓存管理器实例
    """

    def __init__(self) -> None:
        self.logger = get_logger("CacheStrategyManager")
        self._strategies: dict[str, CacheStrategy] = {}
        self._managers: dict[str, UnifiedCacheManager] = {}
        self._lock = threading.RLock()

        # 初始化默认策略
        self._init_default_strategies()

    def _init_default_strategies(self):
        """初始化默认缓存策略"""
        default_strategies = [
            CacheStrategy(
                name="default",
                ttl_seconds=3600,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.MEDIUM,
                max_size=1000,
            ),
            CacheStrategy(
                name="metadata",
                ttl_seconds=7200,
                level=CacheLevel.HYBRID,
                priority=CachePriority.HIGH,
                max_size=500,
            ),
            CacheStrategy(
                name="data",
                ttl_seconds=1800,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.MEDIUM,
                max_size=2000,
            ),
            CacheStrategy(
                name="config",
                ttl_seconds=86400,
                level=CacheLevel.DISK_ONLY,
                priority=CachePriority.LOW,
                max_size=100,
            ),
            CacheStrategy(
                name="indicators",
                ttl_seconds=1800,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.MEDIUM,
                max_size=1500,
            ),
            CacheStrategy(
                name="memory",
                ttl_seconds=3600,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.MEDIUM,
                max_size=1000,
            ),
            CacheStrategy(
                name="redis",
                ttl_seconds=3600,
                level=CacheLevel.DISTRIBUTED,
                priority=CachePriority.HIGH,
                max_size=2000,
            ),
        ]

        for strategy in default_strategies:
            self.register_strategy(strategy)

    def register_strategy(self, strategy: CacheStrategy) -> bool:
        """注册缓存策略"""
        try:
            strategy_name = strategy.name
        except AttributeError as e:
            self.logger.error("注册缓存策略失败 unknown: %s", e)
            return False
        with self._lock:
            self._strategies[strategy_name] = strategy
            self.logger.info("注册缓存策略: %s", strategy_name)
            return True

    def get_cache_manager(self, strategy_name: str | object) -> UnifiedCacheManager | None:
        """获取缓存管理器"""
        try:
            strategy_key = _normalize_strategy_name(strategy_name)
            with self._lock:
                if strategy_key not in self._managers:
                    if strategy_key in self._strategies:
                        strategy = self._strategies[strategy_key]
                        self._managers[strategy_key] = UnifiedCacheManager(strategy)
                    else:
                        self.logger.warning("未找到缓存策略: %s", strategy_key)
                        return None

                return self._managers[strategy_key]
        except (AttributeError, TypeError, ValueError) as e:
            self.logger.error("获取缓存管理器失败 %s: %s", strategy_name, e)
            return None

    def get_strategy(self, name: str) -> CacheStrategy | None:
        """获取缓存策略"""
        with self._lock:
            if name in self._strategies:
                return self._strategies[name]

            # 未命中的策略自动回退为 default 模板，保证调用方始终得到有效策略
            base = self._strategies.get("default")
            try:
                if base:
                    new_strategy = CacheStrategy(
                        name=name,
                        ttl_seconds=base.ttl_seconds,
                        level=base.level,
                        priority=base.priority,
                        max_size=base.max_size,
                        eviction_policy=base.eviction_policy,
                        compression=base.compression,
                        serialization=base.serialization,
                        tags=[*base.tags, "auto-generated"],
                        description=f"auto-generated from default for {name}",
                    )
                else:
                    new_strategy = CacheStrategy(
                        name=name,
                        ttl_seconds=3600,
                        level=CacheLevel.MEMORY_ONLY,
                        priority=CachePriority.MEDIUM,
                        max_size=1000,
                    )
                self._strategies[name] = new_strategy
                self.logger.info("自动创建缓存策略: %s", name)
                return new_strategy
            except (TypeError, ValueError) as exc:
                self.logger.error("创建默认缓存策略失败 %s: %s", name, exc)
                return None

    def list_strategies(self) -> list[str]:
        """列出所有策略名称"""
        return list(self._strategies.keys())

    def remove_strategy(self, name: str) -> bool:
        """移除缓存策略"""
        try:
            with self._lock:
                if name in self._managers:
                    # 清理缓存管理器
                    manager = self._managers[name]
                    manager.clear()
                    del self._managers[name]

                if name in self._strategies:
                    del self._strategies[name]
                    self.logger.info("移除缓存策略: %s", name)
                    return True
                return False
        except (RuntimeError, OSError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("移除缓存策略失败 %s: %s", name, e)
            return False


_cache_strategy_manager: "CacheStrategyManager | None" = None
_manager_lock = threading.Lock()


def get_cache_strategy_manager() -> "CacheStrategyManager":
    """获取全局缓存策略管理器实例"""
    global _cache_strategy_manager

    if _cache_strategy_manager is None:
        with _manager_lock:
            if _cache_strategy_manager is None:
                _cache_strategy_manager = CacheStrategyManager()
    return _cache_strategy_manager


def resolve_cache_strategy_manager(
    cache_strategy_manager: CacheStrategyManagerLike | None = None,
    *,
    owner: object | None = None,
) -> CacheStrategyManagerLike:
    """Resolve cache-strategy manager: injected, owner, then legacy singleton getter."""
    if cache_strategy_manager is not None:
        return cache_strategy_manager

    if owner is not None:
        injected = getattr(owner, "cache_strategy_manager", None)
        if injected is not None:
            return cast(CacheStrategyManagerLike, injected)
        injected_private = getattr(owner, "_cache_strategy_manager", None)
        if injected_private is not None:
            return cast(CacheStrategyManagerLike, injected_private)

    return get_cache_strategy_manager()

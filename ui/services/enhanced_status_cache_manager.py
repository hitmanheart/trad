"""增强版状态缓存管理器

提供统一的状态查询缓存机制，消除UI层重复的状态查询调用。
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, Generic, TypeVar

import streamlit as st

from core.logging.log_config import get_logger

T = TypeVar("T")


class CacheStrategy(Enum):
    """缓存策略枚举"""

    MEMORY_ONLY = "memory_only"  # 仅内存缓存
    SESSION_STATE = "session_state"  # 使用Streamlit会话状态
    HYBRID = "hybrid"  # 混合模式：内存+会话状态


@dataclass
class CacheEntry(Generic[T]):
    """缓存条目"""

    value: T
    timestamp: float
    ttl: float  # 生存时间（秒）
    access_count: int = 0
    last_access: float = 0.0

    def is_expired(self) -> bool:
        """检查是否过期"""
        return time.time() - self.timestamp > self.ttl

    def access(self) -> T:
        """访问缓存值，更新访问统计"""
        self.access_count += 1
        self.last_access = time.time()
        return self.value


class EnhancedStatusCacheManager:
    """增强版状态缓存管理器

    特性：
    1. 多级缓存策略（内存、会话状态、混合）
    2. 智能TTL管理
    3. 线程安全
    4. 访问统计和性能监控
    5. 自动清理过期缓存
    """

    def __init__(self, default_ttl: float = 5.0, strategy: CacheStrategy = CacheStrategy.HYBRID):
        self.default_ttl = default_ttl
        self.strategy = strategy
        self.logger = get_logger(__name__)

        # 内存缓存
        self._memory_cache: dict[str, CacheEntry] = {}
        self._cache_lock = threading.RLock()

        # 性能统计
        self._stats = {"hits": 0, "misses": 0, "evictions": 0, "total_requests": 0}

        # 缓存配置
        self._cache_configs = {
            "task_status": {"ttl": 3.0, "strategy": CacheStrategy.HYBRID},
            "download_progress": {"ttl": 1.0, "strategy": CacheStrategy.SESSION_STATE},
            "service_status": {"ttl": 5.0, "strategy": CacheStrategy.MEMORY_ONLY},
            "unified_status": {"ttl": 2.0, "strategy": CacheStrategy.HYBRID},
        }

    def get_cached_or_fetch(
        self,
        cache_key: str,
        fetch_func: Callable[[], T],
        cache_type: str = "default",
        force_refresh: bool = False,
    ) -> T:
        """获取缓存值或执行获取函数

        Args:
            cache_key: 缓存键
            fetch_func: 获取数据的函数
            cache_type: 缓存类型，用于确定TTL和策略
            force_refresh: 是否强制刷新

        Returns:
            缓存的值或新获取的值
        """
        with self._cache_lock:
            self._stats["total_requests"] += 1

            # 获取缓存配置
            config = self._cache_configs.get(
                cache_type, {"ttl": self.default_ttl, "strategy": self.strategy}
            )

            if not force_refresh:
                # 尝试从缓存获取
                cached_value = self._get_from_cache(cache_key, config["strategy"])
                if cached_value is not None:
                    self._stats["hits"] += 1
                    return cached_value.access()

            # 缓存未命中，执行获取函数
            self._stats["misses"] += 1
            try:
                value = fetch_func()
                self._store_to_cache(cache_key, value, config["ttl"], config["strategy"])
                return value
            except Exception as e:
                self.logger.error(f"获取数据失败 [{cache_key}]: {e}")
                raise

    def _get_from_cache(self, cache_key: str, strategy: CacheStrategy) -> CacheEntry | None:
        """从缓存获取值"""
        if strategy in [CacheStrategy.MEMORY_ONLY, CacheStrategy.HYBRID]:
            entry = self._memory_cache.get(cache_key)
            if entry and not entry.is_expired():
                return entry
            elif entry and entry.is_expired():
                # 清理过期缓存
                del self._memory_cache[cache_key]
                self._stats["evictions"] += 1

        if strategy in [CacheStrategy.SESSION_STATE, CacheStrategy.HYBRID]:
            session_key = f"cache_{cache_key}"
            if session_key in st.session_state:
                entry_data = st.session_state[session_key]
                entry = CacheEntry(**entry_data)
                if not entry.is_expired():
                    return entry
                else:
                    # 清理过期的会话状态缓存
                    del st.session_state[session_key]
                    self._stats["evictions"] += 1

        return None

    def _store_to_cache(self, cache_key: str, value: T, ttl: float, strategy: CacheStrategy):
        """存储到缓存"""
        entry = CacheEntry(value=value, timestamp=time.time(), ttl=ttl)

        if strategy in [CacheStrategy.MEMORY_ONLY, CacheStrategy.HYBRID]:
            self._memory_cache[cache_key] = entry

        if strategy in [CacheStrategy.SESSION_STATE, CacheStrategy.HYBRID]:
            session_key = f"cache_{cache_key}"
            # 将CacheEntry转换为可序列化的字典
            st.session_state[session_key] = {
                "value": value,
                "timestamp": entry.timestamp,
                "ttl": entry.ttl,
                "access_count": entry.access_count,
                "last_access": entry.last_access,
            }

    def invalidate(self, cache_key: str):
        """使指定缓存失效"""
        with self._cache_lock:
            # 清理内存缓存
            if cache_key in self._memory_cache:
                del self._memory_cache[cache_key]

            # 清理会话状态缓存
            session_key = f"cache_{cache_key}"
            if session_key in st.session_state:
                del st.session_state[session_key]

    def invalidate_pattern(self, pattern: str):
        """使匹配模式的缓存失效"""
        with self._cache_lock:
            # 清理内存缓存
            keys_to_remove = [key for key in self._memory_cache.keys() if pattern in key]
            for key in keys_to_remove:
                del self._memory_cache[key]

            # 清理会话状态缓存
            session_keys_to_remove = [
                key
                for key in st.session_state.keys()
                if key.startswith("cache_") and pattern in key
            ]
            for key in session_keys_to_remove:
                del st.session_state[key]

    def clear_all(self):
        """清理所有缓存"""
        with self._cache_lock:
            self._memory_cache.clear()

            # 清理会话状态中的缓存
            cache_keys = [key for key in st.session_state.keys() if key.startswith("cache_")]
            for key in cache_keys:
                del st.session_state[key]

            self.logger.info("所有缓存已清理")

    def cleanup_expired(self):
        """清理过期缓存"""
        with self._cache_lock:
            current_time = time.time()

            # 清理内存缓存中的过期项
            expired_keys = [
                key
                for key, entry in self._memory_cache.items()
                if current_time - entry.timestamp > entry.ttl
            ]

            for key in expired_keys:
                del self._memory_cache[key]
                self._stats["evictions"] += 1

            # 清理会话状态中的过期项
            session_cache_keys = [
                key for key in st.session_state.keys() if key.startswith("cache_")
            ]
            for session_key in session_cache_keys:
                try:
                    entry_data = st.session_state[session_key]
                    if current_time - entry_data["timestamp"] > entry_data["ttl"]:
                        del st.session_state[session_key]
                        self._stats["evictions"] += 1
                except (KeyError, TypeError):
                    # 清理损坏的缓存项
                    del st.session_state[session_key]

    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        with self._cache_lock:
            hit_rate = (self._stats["hits"] / max(self._stats["total_requests"], 1)) * 100

            return {
                "hit_rate": f"{hit_rate:.1f}%",
                "total_requests": self._stats["total_requests"],
                "cache_hits": self._stats["hits"],
                "cache_misses": self._stats["misses"],
                "evictions": self._stats["evictions"],
                "memory_cache_size": len(self._memory_cache),
                "session_cache_size": len(
                    [k for k in st.session_state.keys() if k.startswith("cache_")]
                ),
            }

    def configure_cache_type(self, cache_type: str, ttl: float, strategy: CacheStrategy):
        """配置特定缓存类型的参数"""
        self._cache_configs[cache_type] = {"ttl": ttl, "strategy": strategy}
        self.logger.info(f"缓存类型 {cache_type} 配置已更新: TTL={ttl}s, Strategy={strategy.value}")


# 全局缓存管理器实例
enhanced_cache_manager = EnhancedStatusCacheManager()

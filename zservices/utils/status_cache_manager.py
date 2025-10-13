"""状态缓存管理器

用于优化UI层的状态查询性能，避免重复调用底层服务获取状态信息。
"""
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from typing import Any


@dataclass
class CacheEntry:
    """缓存项目"""

    data: Any
    timestamp: float
    ttl: float  # 存活时间(秒)

    def is_expired(self) -> bool:
        """检查是否过期"""
        return time.time() - self.timestamp > self.ttl


class StatusCacheManager:
    """状态缓存管理器
    
    提供带TTL的缓存机制，以避免频繁调用底层服务获取状态信息。
    """

    def __init__(self):
        self._cache: dict[str, CacheEntry] = {}
        self._lock = Lock()

        # 默认TTL配置
        self._default_ttls = {
            "task_status": 2.0,  # 任务状态缓存
            "download_status": 1.0,  # 下载状态缓存
            "data_status": 5.0,  # 数据状态缓存
            "service_status": 3.0,  # 服务状态缓存
        }

    def get_cached_or_fetch(
        self,
        cache_key: str,
        fetch_func: Callable[[], Any],
        ttl: float | None = None,
        cache_type: str = "default",
    ) -> Any:
        """获取缓存数据或执行获取函数
        
        Args:
            cache_key: 缓存键
            fetch_func: 数据获取函数
            ttl: 自定义TTL，若为None则使用默认值
            cache_type: 缓存类型，用于设定默认TTL
            
        Returns:
            缓存数据或获取到的数据

        """
        with self._lock:
            # 检查缓存是否存在且未过期
            if cache_key in self._cache:
                entry = self._cache[cache_key]
                if not entry.is_expired():
                    return entry.data

            # 缓存不存在或已过期，获取函数
            data = fetch_func()

            # 确定TTL
            if ttl is None:
                ttl = self._default_ttls.get(cache_type, 5.0)

            # 更新缓存
            self._cache[cache_key] = CacheEntry(
                data=data,
                timestamp=time.time(),
                ttl=ttl,
            )
            return data

    def invalidate(self, cache_key: str) -> None:
        """使指定缓存失效"""
        with self._lock:
            if cache_key in self._cache:
                del self._cache[cache_key]

    def invalidate_pattern(self, pattern: str) -> None:
        """使匹配模式的缓存失效"""
        with self._lock:
            keys_to_remove = [key for key in self._cache.keys() if pattern in key]
            for key in keys_to_remove:
                del self._cache[key]

    def clear_all(self) -> None:
        """清除所有缓存"""
        with self._lock:
            self._cache.clear()

    def cleanup_expired(self) -> None:
        """清理过期缓存条目"""
        with self._lock:
            expired_keys = [
                key for key, entry in self._cache.items() if entry.is_expired()
            ]
            for key in expired_keys:
                del self._cache[key]

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        with self._lock:
            total_entries = len(self._cache)
            expired_entries = sum(
                1 for entry in self._cache.values() if entry.is_expired()
            )
            return {
                "total_entries": total_entries,
                "expired_entries": expired_entries,
                "active_entries": total_entries - expired_entries,
            }


# 全局缓存管理器实例
_global_cache_manager: StatusCacheManager | None = None


def get_status_cache_manager() -> StatusCacheManager:
    """获取全局状态缓存管理器实例"""
    global _global_cache_manager
    if _global_cache_manager is None:
        _global_cache_manager = StatusCacheManager()
    return _global_cache_manager

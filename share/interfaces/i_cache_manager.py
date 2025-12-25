"""缓存管理接口定义

定义统一的缓存管理抽象接口，支持多种缓存策略和级别。
通过接口抽象实现缓存层与业务层的解耦。
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from share.types import CacheLevel
from share.types.business.data_types import CachePriority


@dataclass
class CacheStats:
    """缓存统计信息"""

    hit_count: int
    miss_count: int
    total_size: int
    memory_usage: int
    disk_usage: int
    last_updated: datetime


@dataclass
class CacheStrategy:
    """缓存策略配置"""

    name: str
    ttl_seconds: int
    level: CacheLevel
    priority: CachePriority
    max_size: int | None = None
    eviction_policy: str = "lru"
    compression: bool = False
    serialization: str = "pickle"
    tags: list[str] = None

    def __post_init__(self):
        if self.tags is None:
            self.tags = []


class ICacheManager(ABC):
    """缓存管理接口

    定义统一的缓存操作接口，支持:
    - 多级缓存策略
    - 缓存统计和监控
    - 缓存清理和维护
    - 分布式缓存支持
    """

    @abstractmethod
    def get(self, key: str, default: Any = None) -> Any:
        """获取缓存值

        Args:
            key: 缓存键
            default: 默认值

        Returns:
            缓存值或默认值

        """

    @abstractmethod
    def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = 0,
        strategy: str | None = None,
    ) -> bool:
        """设置缓存值

        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间(秒)
            strategy: 缓存策略名称

        Returns:
            是否设置成功

        """

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存

        Args:
            key: 缓存键

        Returns:
            是否删除成功

        """

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查缓存是否存在

        Args:
            key: 缓存键

        Returns:
            是否存在

        """

    @abstractmethod
    def clear(self, pattern: str | None = None) -> int:
        """清理缓存

        Args:
            pattern: 键名模式，None表示清理所有

        Returns:
            清理的缓存数量

        """

    @abstractmethod
    def get_stats(self) -> CacheStats:
        """获取缓存统计信息

        Returns:
            缓存统计信息

        """

    @abstractmethod
    def register_strategy(self, strategy: CacheStrategy) -> bool:
        """注册缓存策略

        Args:
            strategy: 缓存策略配置

        Returns:
            是否注册成功

        """

    @abstractmethod
    def get_strategy(self, name: str) -> CacheStrategy | None:
        """获取缓存策略

        Args:
            name: 策略名称

        Returns:
            缓存策略配置

        """

    @abstractmethod
    def cleanup_expired(self) -> int:
        """清理过期缓存

        Returns:
            清理的缓存数量

        """

    # ---------------------------------------------------------------------
    # Compatibility shims (migration contract)
    #
    # NOTE:
    # - These methods are intentionally non-abstract to avoid breaking existing
    #   implementations during progressive refactoring.
    # - Tests may use `Mock(spec=ICacheManager)` and expect these attributes to exist.
    # ---------------------------------------------------------------------

    def invalidate(self, key: str | None = None, pattern: str | None = None) -> int | bool:
        """Invalidate a single key or keys matching a pattern."""
        raise NotImplementedError

    def refresh(self, key: str, refresh_func: Callable[[], Any], ttl: int | None = None) -> Any:
        """Refresh a cache key with a function and return the refreshed value."""
        raise NotImplementedError

    def get_keys(self, pattern: str | None = None) -> list[str]:
        """Return keys optionally filtered by pattern."""
        raise NotImplementedError

    def get_ttl(self, key: str) -> int | None:
        """Return remaining TTL seconds; None if key missing."""
        raise NotImplementedError

    def set_ttl(self, key: str, ttl: int) -> bool:
        """Set key TTL seconds."""
        raise NotImplementedError

    def get_size(self) -> int:
        """Return cache size (implementation-defined)."""
        raise NotImplementedError

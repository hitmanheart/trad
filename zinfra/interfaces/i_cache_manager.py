"""缓存管理接口定义

定义统一的缓存管理抽象接口。 支持多级缓存和不同存储后端。
通过接口抽象实现缓存策略与业务逻辑的解耦。
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from datetime import timedelta
from typing import Any


@dataclass
class CacheStats:
    """缓存统计信息数据类"""

    hits: int = 0
    misses: int = 0
    hit_rate: float = 0.0
    total_keys: int = 0
    memory_usage: int = 0
    evictions: int = 0


class CacheStrategy(Enum):
    """缓存策略枚举（兼容旧接口，最小满足内存/Redis 场景）"""

    MEMORY = "memory"
    REDIS = "redis"
    DEFAULT = "default"


class ICacheManager(ABC):
    """缓存管理接口

    定义统一的缓存管理抽象。 支持:
    - 多级缓存 (内存、Redis、文件)
    - TTL过期管理
    - 批量操作
    - 缓存统计
    """

    @abstractmethod
    def get(self, key: str, default: Any = None) -> Any:
        """获取缓存值
        Args:
            key: 缓存键
            default: 默认值
        Returns:
            缓存值，不存在时返回default
        """

    @abstractmethod
    def set(self, key: str, value: Any, ttl: int | timedelta | None = None) -> bool:
        """设置缓存值
        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒或timedelta对象）
        Returns:
            设置是否成功
        """

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存

        Args:
            key: 缓存键
        Returns:
            删除是否成功

        """

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查缓存是否存在
        Args:
            key: 缓存键
        Returns:
            缓存是否存在
        """

    @abstractmethod
    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量获取缓存

        Args:
            keys: 缓存键列表
        Returns:
            键值对字典

        """

    @abstractmethod
    def set_many(self, mapping: dict[str, Any], ttl: int | timedelta | None = None) -> bool:
        """批量设置缓存

        Args:
            mapping: 键值对字典
            ttl: 过期时间

        Returns:
            设置是否成功

        """

    @abstractmethod
    def delete_many(self, keys: list[str]) -> int:
        """批量删除缓存

        Args:
            keys: 缓存键列表
        Returns:
            成功删除的数量

        """

    @abstractmethod
    def clear(self, pattern: str | None = None) -> int:
        """清除缓存

        Args:
            pattern: 键模式，None表示清除所有
        Returns:
            清除的数量

        """

    @abstractmethod
    def get_ttl(self, key: str) -> int | None:
        """获取缓存剩余过期时间

        Args:
            key: 缓存键
        Returns:
            剩余秒数, -1表示永不过期, None表示不存在

        """

    @abstractmethod
    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        """设置缓存过期时间

        Args:
            key: 缓存键
            ttl: 过期时间

        Returns:
            设置是否成功

        """

    @abstractmethod
    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            统计信息字典, 包含命中率、大小等

        """

    @abstractmethod
    def get_size(self) -> int:
        """获取缓存大小

        Returns:
            缓存项目数量

        """

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """健康检查
        Returns:
            健康状态信息字典
        """

    @abstractmethod
    def clear_pattern(self, pattern: str) -> int:
        """根据模式清除缓存

        Args:
            pattern: 键模式（支持通配符）

        Returns:
            清除的数量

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

    def refresh(
        self,
        key: str,
        refresh_func: Callable[[], Any],
        ttl: int | timedelta | None = None,
    ) -> Any:
        """Refresh a cache key with a function and return the refreshed value."""
        raise NotImplementedError

    def get_keys(self, pattern: str | None = None) -> list[str]:
        """Return keys optionally filtered by pattern."""
        raise NotImplementedError


class ICacheLayer(ABC):
    """缓存层接口
    定义单个缓存层的接口, 用于多级缓存的实现
    """

    @abstractmethod
    def get_layer_name(self) -> str:
        """获取缓存层名称
        Returns:
            缓存层名称(memory, redis, file等)
        """

    @abstractmethod
    def get_priority(self) -> int:
        """获取缓存层优先级

        Returns:
            优先级数值，越小优先级越高

        """

    @abstractmethod
    def is_available(self) -> bool:
        """检查缓存层是否可用

        Returns:
            是否可用

        """

    @abstractmethod
    def get_capacity(self) -> int | None:
        """获取缓存层容量
        Returns:
            容量限制, None表示无限制
        """

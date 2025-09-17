"""缓存管理接口定义

定义统一的缓存管理抽象接口，支持多级缓存和不同存储后端。
通过接口抽象实现缓存策略与业务逻辑的解耦。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any


@dataclass
class CacheStats:
    """缓存统计信息数据类"""

    hits: int = 0
    misses: int = 0
    hit_rate: float = 0.0
    miss_rate: float = 0.0
    total_keys: int = 0
    memory_usage: int = 0
    memory_entries: int = 0
    disk_entries: int = 0
    total_memory_size: int = 0
    total_disk_size: int = 0
    evictions: int = 0
    last_cleanup: datetime | None = None


class ICacheManager(ABC):
    """缓存管理接口

    定义统一的缓存管理抽象，支持：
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
        pass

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
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存

        Args:
            key: 缓存键

        Returns:
            删除是否成功
        """
        pass

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查缓存是否存在

        Args:
            key: 缓存键

        Returns:
            缓存是否存在
        """
        pass

    @abstractmethod
    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量获取缓存

        Args:
            keys: 缓存键列表

        Returns:
            键值对字典
        """
        pass

    @abstractmethod
    def set_many(self, mapping: dict[str, Any], ttl: int | timedelta | None = None) -> bool:
        """批量设置缓存

        Args:
            mapping: 键值对字典
            ttl: 过期时间

        Returns:
            设置是否成功
        """
        pass

    @abstractmethod
    def delete_many(self, keys: list[str]) -> int:
        """批量删除缓存

        Args:
            keys: 缓存键列表

        Returns:
            成功删除的数量
        """
        pass

    @abstractmethod
    def clear(self, pattern: str | None = None) -> int:
        """清除缓存

        Args:
            pattern: 键模式，None表示清除所有

        Returns:
            清除的数量
        """
        pass

    @abstractmethod
    def get_ttl(self, key: str) -> int | None:
        """获取缓存剩余过期时间

        Args:
            key: 缓存键

        Returns:
            剩余秒数，-1表示永不过期，None表示不存在
        """
        pass

    @abstractmethod
    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        """设置缓存过期时间

        Args:
            key: 缓存键
            ttl: 过期时间

        Returns:
            设置是否成功
        """
        pass

    @abstractmethod
    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            统计信息字典，包含命中率、大小等
        """
        pass

    @abstractmethod
    def get_size(self) -> int:
        """获取缓存大小

        Returns:
            缓存项数量
        """
        pass

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """健康检查

        Returns:
            健康状态信息字典
        """
        pass

    @abstractmethod
    def clear_pattern(self, pattern: str) -> int:
        """根据模式清除缓存

        Args:
            pattern: 键模式（支持通配符）

        Returns:
            清除的数量
        """
        pass

    # 缓存事件通知相关方法
    def enable_cache_events(self) -> bool:
        """启用缓存事件通知

        Returns:
            是否成功启用
        """
        return False

    def disable_cache_events(self) -> bool:
        """禁用缓存事件通知

        Returns:
            是否成功禁用
        """
        return False

    def is_cache_events_enabled(self) -> bool:
        """检查缓存事件通知是否启用

        Returns:
            是否启用缓存事件通知
        """
        return False

    def register_cache_dependency(self, parent_key: str, dependent_key: str) -> bool:
        """注册缓存依赖关系

        Args:
            parent_key: 父缓存键
            dependent_key: 依赖的缓存键

        Returns:
            是否成功注册
        """
        return False


class ICacheLayer(ABC):
    """缓存层接口

    定义单个缓存层的接口，用于多级缓存的实现。
    """

    @abstractmethod
    def get_layer_name(self) -> str:
        """获取缓存层名称

        Returns:
            缓存层名称 (memory, redis, file等)
        """
        pass

    @abstractmethod
    def get_priority(self) -> int:
        """获取缓存层优先级

        Returns:
            优先级数字，越小优先级越高
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """检查缓存层是否可用

        Returns:
            是否可用
        """
        pass

    @abstractmethod
    def get_capacity(self) -> int | None:
        """获取缓存层容量

        Returns:
            容量限制，None表示无限制
        """
        pass

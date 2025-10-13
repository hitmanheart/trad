"""缓存管理器接口定义
定义统一的缓存管理器接口，整合现有的UnifiedCacheManager、ui_cache_manager等功能。
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from enum import Enum
from typing import Any


class CacheLevel(Enum):
    """缓存级别"""

    MEMORY = "memory"           # 内存缓存
    SESSION = "session"         # 会话缓存
    PERSISTENT = "persistent"   # 持久化缓存
    DISTRIBUTED = "distributed" # 分布式缓存

class CacheStrategy(Enum):
    """缓存策略"""

    LRU = "lru"                # 最近最少使用
    LFU = "lfu"                # 最少使用频率
    FIFO = "fifo"              # 先进先出
    TTL = "ttl"                # 基于时间
    ADAPTIVE = "adaptive"       # 自适应


class ICacheManager(ABC):
    """缓存管理器接口"""

    @abstractmethod
    def set(self, key: str, value: Any, ttl: int | None = None,
            level: CacheLevel = CacheLevel.MEMORY) -> bool:
        """设置缓存

        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间(秒)
            level: 缓存级别

        Returns:
            是否设置成功

        """

    @abstractmethod
    def get(self, key: str, default: Any = None,
            level: CacheLevel | None = None) -> Any:
        """获取缓存

        Args:
            key: 缓存键
            default: 默认值
            level: 缓存级别

        Returns:
            缓存值

        """

    @abstractmethod
    def delete(self, key: str, level: CacheLevel | None = None) -> bool:
        """删除缓存"""

    @abstractmethod
    def exists(self, key: str, level: CacheLevel | None = None) -> bool:
        """检查缓存是否存在"""

    @abstractmethod
    def clear(self, pattern: str | None = None,
              level: CacheLevel | None = None) -> int:
        """清除缓存

        Args:
            pattern: 键模式，支持通配符
            level: 缓存级别

        Returns:
            清除的缓存数量

        """

    @abstractmethod
    def get_or_set(self, key: str, factory: Callable[[], Any],
                   ttl: int | None = None,
                   level: CacheLevel = CacheLevel.MEMORY) -> Any:
        """获取缓存，不存在则通过工厂函数创建

        Args:
            key: 缓存键
            factory: 工厂函数
            ttl: 过期时间
            level: 缓存级别

        Returns:
            缓存值

        """

    @abstractmethod
    def get_cache_info(self, level: CacheLevel | None = None) -> dict[str, Any]:
        """获取缓存信息"""

    @abstractmethod
    def get_hit_rate(self, level: CacheLevel | None = None) -> float:
        """获取缓存命中率"""

    @abstractmethod
    def set_cache_strategy(self, level: CacheLevel, strategy: CacheStrategy) -> None:
        """设置缓存策略"""

    @abstractmethod
    def preload_cache(self, keys: list[str], factory: Callable[[str], Any]) -> dict[str, bool]:
        """预加载缓存"""

    @abstractmethod
    def invalidate_pattern(self, pattern: str, level: CacheLevel | None = None) -> int:
        """根据模式失效缓存"""

    @abstractmethod
    def get_cache_size(self, level: CacheLevel | None = None) -> int:
        """获取缓存大小"""

    @abstractmethod
    def optimize_cache(self) -> dict[str, Any]:
        """优化缓存"""

"""缓存管理接口定义

SSOT：本接口作为系统内统一缓存契约，供各层通过 DI 使用。
目标：统一签名、统一语义、减少迁移期 shim/兼容分支。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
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
    """缓存策略枚举（最小满足内存/Redis 场景）。"""

    MEMORY = "memory"
    REDIS = "redis"
    DEFAULT = "default"


class ICacheManager(ABC):
    """缓存管理接口。

    约束：只定义稳定、可长期维护的最小契约；不保留迁移期 invalidate/refresh 等 shim。
    """

    @abstractmethod
    def get(self, key: str, default: object = None) -> object:
        """获取缓存值。"""

    @abstractmethod
    def set(self, key: str, value: object, ttl: int | timedelta | None = None) -> bool:
        """设置缓存值。"""

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存。"""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查缓存是否存在。"""

    @abstractmethod
    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量获取缓存。"""

    @abstractmethod
    def set_many(self, mapping: dict[str, Any], ttl: int | timedelta | None = None) -> bool:
        """批量设置缓存。"""

    @abstractmethod
    def delete_many(self, keys: list[str]) -> int:
        """批量删除缓存。"""

    @abstractmethod
    def clear(self, pattern: str | None = None) -> int:
        """清除缓存；pattern 为 None 表示清空所有。"""

    @abstractmethod
    def get_ttl(self, key: str) -> int | None:
        """获取缓存剩余 TTL（秒）。"""

    @abstractmethod
    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        """设置缓存 TTL（秒）。"""

    @abstractmethod
    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息。"""

    @abstractmethod
    def get_size(self) -> int:
        """获取缓存项目数量。"""

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """缓存健康检查。"""

    @abstractmethod
    def clear_pattern(self, pattern: str) -> int:
        """按 pattern 清理缓存。"""

    @abstractmethod
    def get_keys(self) -> list[str]:
        """获取所有缓存键。"""

"""验证缓存管理器接口定义

定义统一的验证缓存管理抽象接口，支持验证结果的缓存、查询和管理功能。
通过接口抽象实现验证缓存管理器与业务层的解耦。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class ValidationStatus(Enum):
    """验证状态枚举"""

    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    WARNING = "warning"
    SKIPPED = "skipped"


class CacheScope(Enum):
    """缓存范围枚举"""

    SESSION = "session"
    DAILY = "daily"
    WEEKLY = "weekly"
    PERSISTENT = "persistent"


@dataclass
class ValidationCacheEntry:
    """验证缓存条目"""

    cache_key: str
    validation_id: str
    status: ValidationStatus
    result: Any
    created_at: datetime
    expires_at: datetime | None
    scope: CacheScope
    metadata: dict[str, Any]
    tags: list[str]


@dataclass
class ValidationCacheStats:
    """验证缓存统计"""

    total_entries: int
    hit_count: int
    miss_count: int
    hit_rate: float
    cache_size_bytes: int
    expired_entries: int
    last_cleanup: datetime


class IValidationCacheManager(ABC):
    """验证缓存管理器接口
    
    定义统一的验证缓存管理接口，支持:
    - 验证结果缓存和查询
    - 缓存生命周期管理
    - 缓存统计和监控
    - 缓存清理和维护
    """

    @abstractmethod
    def cache_validation_result(self, validation_id: str, result: Any,
                              ttl: int | None = None,
                              scope: CacheScope = CacheScope.SESSION,
                              tags: list[str] | None = None) -> str:
        """缓存验证结果
        
        Args:
            validation_id: 验证ID
            result: 验证结果
            ttl: 过期时间(秒)，None表示使用默认值
            scope: 缓存范围
            tags: 标签列表
            
        Returns:
            缓存键

        """

    @abstractmethod
    def get_cached_result(self, validation_id: str) -> ValidationCacheEntry | None:
        """获取缓存的验证结果
        
        Args:
            validation_id: 验证ID
            
        Returns:
            缓存条目，不存在或已过期时返回None

        """

    @abstractmethod
    def get_cached_result_by_key(self, cache_key: str) -> ValidationCacheEntry | None:
        """通过缓存键获取验证结果
        
        Args:
            cache_key: 缓存键
            
        Returns:
            缓存条目，不存在或已过期时返回None

        """

    @abstractmethod
    def invalidate_cache(self, validation_id: str) -> bool:
        """使缓存失效
        
        Args:
            validation_id: 验证ID
            
        Returns:
            是否成功使缓存失效

        """

    @abstractmethod
    def invalidate_cache_by_key(self, cache_key: str) -> bool:
        """通过缓存键使缓存失效
        
        Args:
            cache_key: 缓存键
            
        Returns:
            是否成功使缓存失效

        """

    @abstractmethod
    def invalidate_cache_by_tags(self, tags: list[str]) -> int:
        """通过标签使缓存失效
        
        Args:
            tags: 标签列表
            
        Returns:
            失效的缓存条目数量

        """

    @abstractmethod
    def clear_cache(self, scope: CacheScope | None = None) -> int:
        """清理缓存
        
        Args:
            scope: 缓存范围，None表示清理所有
            
        Returns:
            清理的缓存条目数量

        """

    @abstractmethod
    def cleanup_expired(self) -> int:
        """清理过期缓存
        
        Returns:
            清理的过期条目数量

        """

    @abstractmethod
    def get_cache_stats(self) -> ValidationCacheStats:
        """获取缓存统计信息
        
        Returns:
            缓存统计信息

        """

    @abstractmethod
    def list_cached_validations(self, status: ValidationStatus | None = None,
                              scope: CacheScope | None = None,
                              tags: list[str] | None = None,
                              limit: int = 100) -> list[ValidationCacheEntry]:
        """列出缓存的验证结果
        
        Args:
            status: 过滤状态，None表示所有状态
            scope: 过滤范围，None表示所有范围
            tags: 过滤标签，None表示所有标签
            limit: 返回数量限制
            
        Returns:
            缓存条目列表

        """

    @abstractmethod
    def exists(self, validation_id: str) -> bool:
        """检查验证结果是否已缓存
        
        Args:
            validation_id: 验证ID
            
        Returns:
            是否存在有效缓存

        """

    @abstractmethod
    def update_cache_metadata(self, cache_key: str, metadata: dict[str, Any]) -> bool:
        """更新缓存元数据
        
        Args:
            cache_key: 缓存键
            metadata: 新的元数据
            
        Returns:
            是否更新成功

        """

    @abstractmethod
    def extend_cache_ttl(self, cache_key: str, additional_seconds: int) -> bool:
        """延长缓存过期时间
        
        Args:
            cache_key: 缓存键
            additional_seconds: 延长的秒数
            
        Returns:
            是否延长成功

        """

"""验证缓存管理器实现类

实现IValidationCacheManager接口，内部委托给zinfra.persistence.ValidationCacheManager�?遵循适配器模式，提供统一的验证缓存管理服务�?"""

import logging
from datetime import datetime
from typing import Any

from share.interfaces import (
    CacheScope,
    IValidationCacheManager,
    ValidationCacheEntry,
    ValidationCacheStats,
    ValidationStatus,
)


class ValidationCacheManagerImpl(IValidationCacheManager):
    """验证缓存管理器实现类
    
    实现IValidationCacheManager接口，提供统一的验证缓存管理功能�?    内部委托给zinfra.persistence.ValidationCacheManager进行具体实现�?    """

    def __init__(self, validation_cache_manager=None):
        """初始化验证缓存管理器实现
        
        Args:
            validation_cache_manager: 验证缓存管理器实例，None时自动创�?        """
        if validation_cache_manager is None:
            # 延迟导入，避免循环依�?            try:
                from zinfra.persistence.validation_cache_manager import ValidationCacheManager
                validation_cache_manager = ValidationCacheManager()
            except ImportError:
                validation_cache_manager = None
        
        self._validation_cache_manager = validation_cache_manager
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info("ValidationCacheManagerImpl初始化完�?)

    def cache_validation_result(self, key: str, result: Any, 
                              status: ValidationStatus = ValidationStatus.PASSED,
                              scope: CacheScope = CacheScope.SESSION,
                              ttl_seconds: int = 3600,
                              metadata: dict[str, Any] | None = None) -> bool:
        """缓存验证结果
        
        Args:
            key: 缓存�?            result: 验证结果
            status: 验证状�?            scope: 缓存范围
            ttl_seconds: 生存时间（秒�?            metadata: 元数�?            
        Returns:
            是否缓存成功
        """
        try:
            self.logger.info(f"缓存验证结果: {key}, 状�? {status.value}, 范围: {scope.value}")
            
            # 构造缓存条目（注释掉未使用的变量）
            # entry = ValidationCacheEntry(
            #     key=key,
            #     result=result,
            #     status=status,
            #     scope=scope,
            #     created_at=datetime.now(),
            #     expires_at=datetime.now() + timedelta(seconds=ttl_seconds),
            #     metadata=metadata or {}
            # )
            
            # 调用底层服务缓存结果
            return self._validation_cache_manager.cache_result(
                key=key,
                result=result,
                status=status.value,
                scope=scope.value,
                ttl_seconds=ttl_seconds,
                metadata=metadata
            )
        except Exception as e:
            self.logger.error(f"缓存验证结果失败: {e}")
            return False

    def get_cached_result(self, key: str, 
                         scope: CacheScope = CacheScope.SESSION) -> ValidationCacheEntry | None:
        """获取缓存的验证结�?        
        Args:
            key: 缓存�?            scope: 缓存范围
            
        Returns:
            缓存条目，不存在或过期时返回None
        """
        try:
            self.logger.debug(f"获取缓存结果: {key}, 范围: {scope.value}")
            
            # 调用底层服务获取缓存
            cached_data = self._validation_cache_manager.get_cached_result(key, scope.value)
            
            if cached_data is None:
                return None
            
            # 构造缓存条目对�?            return ValidationCacheEntry(
                key=key,
                result=cached_data.get('result'),
                status=ValidationStatus(cached_data.get('status', 'VALID')),
                scope=scope,
                created_at=cached_data.get('created_at', datetime.now()),
                expires_at=cached_data.get('expires_at', datetime.now()),
                metadata=cached_data.get('metadata', {})
            )
        except Exception as e:
            self.logger.error(f"获取缓存结果失败: {e}")
            return None

    def invalidate_cache(self, key: str, 
                        scope: CacheScope = CacheScope.SESSION) -> bool:
        """使缓存失�?        
        Args:
            key: 缓存�?            scope: 缓存范围
            
        Returns:
            是否成功使缓存失�?        """
        try:
            self.logger.info(f"使缓存失�? {key}, 范围: {scope.value}")
            return self._validation_cache_manager.invalidate_cache(key, scope.value)
        except Exception as e:
            self.logger.error(f"使缓存失效失�? {e}")
            return False

    def clear_cache(self, scope: CacheScope | None = None,
                   pattern: str | None = None) -> int:
        """清理缓存
        
        Args:
            scope: 缓存范围，None时清理所有范�?            pattern: 键模式，None时清理所有键
            
        Returns:
            清理的缓存条目数�?        """
        try:
            scope_value = scope.value if scope else None
            self.logger.info(f"清理缓存: 范围={scope_value}, 模式={pattern}")
            
            return self._validation_cache_manager.clear_cache(
                scope=scope_value,
                pattern=pattern
            )
        except Exception as e:
            self.logger.error(f"清理缓存失败: {e}")
            return 0

    def cleanup_expired(self, scope: CacheScope | None = None) -> int:
        """清理过期缓存
        
        Args:
            scope: 缓存范围，None时清理所有范�?            
        Returns:
            清理的过期缓存条目数�?        """
        try:
            scope_value = scope.value if scope else None
            self.logger.info(f"清理过期缓存: 范围={scope_value}")
            
            return self._validation_cache_manager.cleanup_expired(scope=scope_value)
        except Exception as e:
            self.logger.error(f"清理过期缓存失败: {e}")
            return 0

    def get_cache_stats(self, scope: CacheScope | None = None) -> ValidationCacheStats:
        """获取缓存统计信息
        
        Args:
            scope: 缓存范围，None时统计所有范�?            
        Returns:
            缓存统计信息
        """
        try:
            scope_value = scope.value if scope else None
            self.logger.debug(f"获取缓存统计: 范围={scope_value}")
            
            # 调用底层服务获取统计信息
            stats_data = self._validation_cache_manager.get_cache_stats(scope=scope_value)
            
            # 构造统计信息对�?            return ValidationCacheStats(
                total_entries=stats_data.get('total_entries', 0),
                valid_entries=stats_data.get('valid_entries', 0),
                invalid_entries=stats_data.get('invalid_entries', 0),
                expired_entries=stats_data.get('expired_entries', 0),
                hit_count=stats_data.get('hit_count', 0),
                miss_count=stats_data.get('miss_count', 0),
                hit_rate=stats_data.get('hit_rate', 0.0),
                memory_usage_bytes=stats_data.get('memory_usage_bytes', 0),
                oldest_entry=stats_data.get('oldest_entry'),
                newest_entry=stats_data.get('newest_entry'),
                scope_stats=stats_data.get('scope_stats', {})
            )
        except Exception as e:
            self.logger.error(f"获取缓存统计失败: {e}")
            return ValidationCacheStats(
                total_entries=0,
                valid_entries=0,
                invalid_entries=0,
                expired_entries=0,
                hit_count=0,
                miss_count=0,
                hit_rate=0.0,
                memory_usage_bytes=0,
                oldest_entry=None,
                newest_entry=None,
                scope_stats={}
            )

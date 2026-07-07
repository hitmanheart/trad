"""验证缓存管理器实现类

实现IValidationCacheManager接口，内部委托给zinfra.persistence.ValidationCacheManager。
遵循适配器模式，提供统一的验证缓存管理服务。
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from share.interfaces import (
    CacheScope,
    IValidationCacheManager,
    ValidationCacheEntry,
    ValidationCacheStats,
    ValidationStatus,
)
from zinfra.logging import get_logger

JsonDict = dict[str, object]


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _int_value(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_value(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class _ValidationCacheBackend(Protocol):
    def cache_file_validation_result(
        self,
        *,
        file_path: str,
        data_type: str,
        rules: list[str],
        result: object,
        ttl: int | None,
    ) -> bool: ...

    def get_cached_file_validation_result(
        self,
        *,
        file_path: str,
        data_type: str,
        rules: list[str],
    ) -> object | None: ...

    def get_cache_stats(self) -> JsonDict: ...


class ValidationCacheManagerImpl(IValidationCacheManager):
    """验证缓存管理器实现类

    实现IValidationCacheManager接口，提供统一的验证缓存管理功能。
    内部委托给zinfra.persistence.ValidationCacheManager进行具体实现。
    """

    def __init__(self, validation_cache_manager: _ValidationCacheBackend | None = None) -> None:
        """初始化验证缓存管理器实现

        Args:
            validation_cache_manager: 验证缓存管理器实例，None时自动创建
        """
        if validation_cache_manager is None:
            # 延迟导入，避免循环依赖
            try:
                from zinfra.persistence.validation_cache_manager import ValidationCacheManager

                validation_cache_manager = ValidationCacheManager()
            except ImportError:
                validation_cache_manager = None

        self._validation_cache_manager = validation_cache_manager
        self.logger = get_logger(self.__class__.__name__)
        self.logger.info("ValidationCacheManagerImpl初始化完成")

    def cache_validation_result(
        self,
        validation_id: str,
        result: object,
        ttl: int | None = None,
        scope: CacheScope = CacheScope.SESSION,
        tags: list[str] | None = None,
    ) -> str:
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
        try:
            self.logger.info("缓存验证结果: %s, 范围: %s", validation_id, scope.value)

            # 调用底层服务缓存结果
            if self._validation_cache_manager:
                # 构造缓存键
                cache_key = f"validation_{validation_id}_{scope.value}"

                # 调用底层缓存方法（根据实际实现调整）
                success = self._validation_cache_manager.cache_file_validation_result(
                    file_path=validation_id,  # 临时使用validation_id作为文件路径
                    data_type="validation",  # 临时数据类型
                    rules=tags or [],  # 临时使用tags作为规则
                    result=result,
                    ttl=ttl,
                )

                if success:
                    return cache_key

            self.logger.error("缓存验证结果失败: 底层服务不可用")
            return ""
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("缓存验证结果失败: %s", e)
            return ""

    def get_cached_result(self, validation_id: str) -> ValidationCacheEntry | None:
        """获取缓存的验证结果

        Args:
            validation_id: 验证ID

        Returns:
            缓存条目，不存在或已过期时返回None
        """
        try:
            self.logger.debug("获取缓存结果: %s", validation_id)

            # 调用底层服务获取缓存
            if self._validation_cache_manager:
                # 调用底层获取缓存方法（根据实际实现调整）
                cached_data = self._validation_cache_manager.get_cached_file_validation_result(
                    file_path=validation_id,  # 临时使用validation_id作为文件路径
                    data_type="validation",  # 临时数据类型
                    rules=[],  # 临时空规则
                )

                if cached_data is not None:
                    # 构造缓存条目对象
                    return ValidationCacheEntry(
                        cache_key=f"validation_{validation_id}",
                        validation_id=validation_id,
                        status=ValidationStatus.PASSED,
                        result=cached_data,
                        created_at=datetime.now(),
                        expires_at=None,
                        scope=CacheScope.SESSION,
                        metadata={},
                        tags=[],
                    )
            return None
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取缓存结果失败: %s", e)
            return None

    def get_cached_result_by_key(self, cache_key: str) -> ValidationCacheEntry | None:
        """通过缓存键获取验证结果

        Args:
            cache_key: 缓存键

        Returns:
            缓存条目，不存在或已过期时返回None
        """
        # 简单实现，实际应该根据缓存键查找
        return None

    def invalidate_cache(self, validation_id: str) -> bool:
        """使缓存失效

        Args:
            validation_id: 验证ID

        Returns:
            是否成功使缓存失效
        """
        try:
            self.logger.info("使缓存失效: %s", validation_id)
            # 简单实现，实际应该调用底层失效方法
            return True
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("使缓存失效失败: %s", e)
            return False

    def invalidate_cache_by_key(self, cache_key: str) -> bool:
        """通过缓存键使缓存失效

        Args:
            cache_key: 缓存键

        Returns:
            是否成功使缓存失效
        """
        # 简单实现
        return True

    def invalidate_cache_by_tags(self, tags: list[str]) -> int:
        """通过标签使缓存失效

        Args:
            tags: 标签列表

        Returns:
            失效的缓存条目数量
        """
        # 简单实现
        return 0

    def clear_cache(self, scope: CacheScope | None = None) -> int:
        """清理缓存

        Args:
            scope: 缓存范围，None表示清理所有

        Returns:
            清理的缓存条目数量
        """
        try:
            scope_value = scope.value if scope else "all"
            self.logger.info("清理缓存: 范围=%s", scope_value)

            # 简单实现
            return 0
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("清理缓存失败: %s", e)
            return 0

    def cleanup_expired(self) -> int:
        """清理过期缓存

        Returns:
            清理的过期条目数量
        """
        try:
            self.logger.info("清理过期缓存")

            # 简单实现
            return 0
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("清理过期缓存失败: %s", e)
            return 0

    def get_cache_stats(self) -> ValidationCacheStats:
        """获取缓存统计信息

        Returns:
            缓存统计信息
        """
        try:
            self.logger.debug("获取缓存统计")

            # 调用底层服务获取统计信息
            if self._validation_cache_manager:
                stats_data = _dict_value(self._validation_cache_manager.get_cache_stats())

                # 计算总条目数
                hit_count = _int_value(stats_data.get("cache_hits"))
                miss_count = _int_value(stats_data.get("cache_misses"))
                total_entries = hit_count + miss_count

                # 构造统计信息对象
                return ValidationCacheStats(
                    total_entries=total_entries,
                    hit_count=hit_count,
                    miss_count=miss_count,
                    hit_rate=_float_value(stats_data.get("hit_rate")),
                    cache_size_bytes=0,
                    expired_entries=0,
                    last_cleanup=datetime.now(),
                )

            # 默认统计信息
            return ValidationCacheStats(
                total_entries=0,
                hit_count=0,
                miss_count=0,
                hit_rate=0.0,
                cache_size_bytes=0,
                expired_entries=0,
                last_cleanup=datetime.now(),
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取缓存统计失败: %s", e)
            return ValidationCacheStats(
                total_entries=0,
                hit_count=0,
                miss_count=0,
                hit_rate=0.0,
                cache_size_bytes=0,
                expired_entries=0,
                last_cleanup=datetime.now(),
            )

    def list_cached_validations(
        self,
        status: ValidationStatus | None = None,
        scope: CacheScope | None = None,
        tags: list[str] | None = None,
        limit: int = 100,
    ) -> list[ValidationCacheEntry]:
        """列出缓存的验证结果

        Args:
            status: 过滤状态，None表示所有状态
            scope: 过滤范围，None表示所有范围
            tags: 过滤标签，None表示所有标签
            limit: 返回数量限制

        Returns:
            缓存条目列表
        """
        # 简单实现
        return []

    def exists(self, validation_id: str) -> bool:
        """检查验证结果是否已缓存

        Args:
            validation_id: 验证ID

        Returns:
            是否存在有效缓存
        """
        # 简单实现
        return False

    def update_cache_metadata(self, cache_key: str, metadata: Mapping[str, object]) -> bool:
        """更新缓存元数据

        Args:
            cache_key: 缓存键
            metadata: 新的元数据

        Returns:
            是否更新成功
        """
        # 简单实现
        return True

    def extend_cache_ttl(self, cache_key: str, additional_seconds: int) -> bool:
        """延长缓存过期时间

        Args:
            cache_key: 缓存键
            additional_seconds: 延长的秒数

        Returns:
            是否延长成功
        """
        # 简单实现
        return True

#!/usr/bin/env python3
"""验证服务工厂

提供统一验证服务实例创建和管理，集成缓存和性能监控功能
主要功能:
1. 创建不同类型的验证服务实例
2. 提供缓存管理能力
3. 集成性能监控
4. 线程安全的单例模式
Author: AI Assistant
Date: 2024-12-19
"""

import logging
from typing import Any

from share.interfaces import IUnifiedDataValidationService
from zinfra.base.factory_base import ThreadSafeFactory
from zinfra.persistence.cache_strategy_manager import (
    CacheLevel,
    CachePriority,
    CacheStrategy,
    UnifiedCacheManager,
)
from zinfra.persistence.unified_data_validation_service_impl import (
    UnifiedDataValidationServiceImpl,
)
from zinfra.persistence.validation_cache_manager import ValidationCacheManager
from zinfra.web_performance.unified_performance_engine.performance_monitor import PerformanceMonitor

logger = logging.getLogger(__name__)


class ValidationServiceFactory(ThreadSafeFactory[IUnifiedDataValidationService]):
    """验证服务工厂

    负责创建验证服务实例，提供缓存和性能监控能力
    继承ThreadSafeFactory以提供线程安全的单例模式
    """

    def __init__(self):
        super().__init__()
        self._cache_manager: ValidationCacheManager | None = None
        self._performance_monitor: PerformanceMonitor | None = None

    def _create_instance(
        self,
        service_type: str = "default",
        **kwargs,
    ) -> IUnifiedDataValidationService:
        """创建验证服务实例

        Args:
            service_type: 服务类型
            **kwargs: 额外参数
        Returns:
            验证服务实例

        """
        try:
            cache_manager = self._get_cache_manager()
            performance_monitor = self._get_performance_monitor()

            # 创建验证服务实例
            service = UnifiedDataValidationServiceImpl(
                cache_manager=cache_manager,
                performance_monitor=performance_monitor,
                **kwargs,
            )

            logger.info(f"创建验证服务实例成功: {service_type}")
            return service

        except Exception as e:
            logger.error(f"创建验证服务实例失败: {service_type} - {e}")
            raise

    def _get_cache_manager(self) -> ValidationCacheManager:
        """获取缓存管理器"""
        if self._cache_manager is None:
            # 创建性能监控器
            performance_monitor = self._get_performance_monitor()

            # 创建统一缓存管理器
            cache_strategy = CacheStrategy(
                name="validation_cache",
                ttl_seconds=3600,  # 1小时
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.MEDIUM,
                max_size=10000,
            )
            memory_cache = UnifiedCacheManager(cache_strategy)
            self._cache_manager = ValidationCacheManager(
                cache_manager=memory_cache,
                performance_monitor=performance_monitor,
                default_ttl=3600,
                max_cache_size=10000,
            )
        return self._cache_manager

    def _get_performance_monitor(self) -> PerformanceMonitor:
        """获取性能监控器"""
        if self._performance_monitor is None:
            self._performance_monitor = PerformanceMonitor()
        return self._performance_monitor

    def create_default_service(self) -> IUnifiedDataValidationService:
        """创建默认验证服务
        Returns:
            统一验证服务实例
        """
        return self.get_instance(service_type="default")

    def create_stock_service(self) -> IUnifiedDataValidationService:
        """创建股票数据验证服务
        Returns:
            股票数据验证服务实例
        """
        return self.get_instance(service_type="stock")

    def create_fund_service(self) -> IUnifiedDataValidationService:
        """创建基金数据验证服务
        Returns:
            基金数据验证服务实例
        """
        return self.get_instance(service_type="fund")

    def create_index_service(self) -> IUnifiedDataValidationService:
        """创建指数数据验证服务
        Returns:
            指数数据验证服务实例
        """
        return self.get_instance(service_type="index")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息
        Returns:
            缓存统计字典
        """
        if self._cache_manager:
            return self._cache_manager.get_stats()
        return {}

    def get_performance_report(self) -> dict[str, Any]:
        """获取性能报告
        Returns:
            性能报告字典
        """
        if self._performance_monitor:
            return self._performance_monitor.get_performance_report()
        return {}

    def reset_metrics(self) -> None:
        """重置所有指标"""
        if self._cache_manager:
            self._cache_manager.reset_stats()
        if self._performance_monitor:
            self._performance_monitor.reset_metrics()

    def is_healthy(self) -> bool:
        """检查服务健康状态
        Returns:
            是否健康
        """
        try:
            # 检查缓存管理器
            if self._cache_manager and not self._cache_manager.is_healthy():
                return False

            # 检查性能监控器
            if self._performance_monitor and not self._performance_monitor.is_healthy():
                return False

            return True

        except Exception as e:
            logger.error(f"健康检查异常: {e}")
            return False

    def get_slow_queries(self, slow_ms: int = 1000, very_slow_ms: int = 5000) -> dict[str, Any]:
        """获取慢查询统计

        Args:
            slow_ms: 慢查询阈值（毫秒）
            very_slow_ms: 非常慢查询阈值（毫秒）
        Returns:
            慢查询统计字典

        """
        if self._performance_monitor:
            return self._performance_monitor.get_slow_queries(slow_ms, very_slow_ms)
        return {}

    def clear_cache(self) -> None:
        """清空所有缓存"""
        if self._cache_manager:
            self._cache_manager.clear_all_cache()


# 全局单例实例
_validation_service_factory_instance: ValidationServiceFactory | None = None


def get_validation_service_factory() -> ValidationServiceFactory:
    """获取验证服务工厂实例
    Returns:
        ValidationServiceFactory实例
    """
    global _validation_service_factory_instance
    if _validation_service_factory_instance is None:
        _validation_service_factory_instance = ValidationServiceFactory()
    return _validation_service_factory_instance


def reset_validation_service_factory() -> None:
    """重置验证服务工厂实例（主要用于测试）"""
    global _validation_service_factory_instance
    _validation_service_factory_instance = None

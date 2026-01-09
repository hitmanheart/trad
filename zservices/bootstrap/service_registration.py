"""zservices层服务注册模块
将原本在zinfra.di.service_bootstrap中的zservices适配器注册逻辑移到这里，避免zinfra层对zservices层的依赖，解决循环依赖问题。"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zinfra.di.container import Container

from zinfra.di.container import LifecycleScope


class ZServicesRegistration:
    """zservices层服务注册器"""

    def __init__(self, container: Container):
        self.container = container

    def register_zservices_adapters(self) -> None:
        """注册zservices层的适配器实现"""

        # 目录服务 - 使用Share层接口和zservices适配器实现
        def create_catalog_service():
            """创建目录服务实例的工厂函数"""
            try:
                # 使用zservices适配器实现Share层接口
                from zservices.adapters import CatalogServiceImpl

                return CatalogServiceImpl()
            except ImportError:
                # 回退到直接使用zinfra实现
                try:
                    from zinfra.persistence.catalog_service import CatalogService

                    return CatalogService()
                except ImportError:
                    return None

        self.container.register(
            "ICatalogService",
            create_catalog_service,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 数据完整性服务 - 使用Share层接口和zservices适配器实现
        def create_data_integrity_service():
            """创建数据完整性服务实例的工厂函数"""
            try:
                from zservices.adapters import DataIntegrityServiceImpl

                return DataIntegrityServiceImpl()
            except ImportError:
                return None

        self.container.register(
            "IDataIntegrityService",
            create_data_integrity_service,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 市场数据提供者 - 使用Share层接口和zservices适配器实现
        def create_market_data_provider():
            """创建市场数据提供者实例的工厂函数"""
            try:
                from zservices.adapters import MarketDataProviderImpl

                return MarketDataProviderImpl()
            except ImportError:
                return None

        self.container.register(
            "IMarketDataProvider",
            create_market_data_provider,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 验证缓存管理器 - 使用Share层接口和zservices适配器实现
        def create_validation_cache_manager():
            """创建验证缓存管理器实例的工厂函数"""
            try:
                from zservices.adapters import ValidationCacheManagerImpl

                return ValidationCacheManagerImpl()
            except ImportError:
                return None

        self.container.register(
            "IValidationCacheManager",
            create_validation_cache_manager,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # ---- Web UI 交易计划页依赖（仅真实能力；缺失则返回 None，由 UI 空态处理） ----
        def create_planner():
            try:
                from strategies.planner import Planner

                return Planner()
            except Exception:
                return None

        self.container.register(
            "planner",
            create_planner,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        def create_market_env_judge():
            try:
                from zservices.market_env.market_env_factory import create_market_env_judge

                config_manager = None
                try:
                    candidate = self.container.resolve("IConfigManager")
                    if hasattr(candidate, "get_config"):
                        config_manager = candidate
                except Exception:
                    config_manager = None

                if config_manager is None:
                    return create_market_env_judge()
                return create_market_env_judge(config_manager=config_manager)
            except Exception:
                return None

        self.container.register(
            "market_env_judge",
            create_market_env_judge,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # ---- Web UI 进化监控依赖（真实能力；缺失则返回 None，由 UI 空态处理） ----
        def create_evolution_monitor():
            try:
                from zservices.governance.evolution_monitor_service import (
                    EvolutionMonitorService,
                )

                return EvolutionMonitorService()
            except Exception:
                return None

        self.container.register(
            "evolution_monitor",
            create_evolution_monitor,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

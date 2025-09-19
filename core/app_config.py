"""应用程序配置和依赖注入设置

统一管理应用程序的依赖注入配置，提供组件注册和初始化功能。
"""

import logging

# 配置管理实现
from config import UnifiedConfigManagerV2

# 缓存层实现
from core.cache import MemoryCacheManager, MultiLevelCacheManager, RedisCacheManager

# 数据层实现
from core.data import (
    DataLoaderImpl,
    EnhancedDataManagerImpl,
    data_orchestrator,
    data_service_coordinator_adapter,
    data_service_registry,
)
from core.data.catalog_service import CatalogService
from core.data.unified_data_access_service import UnifiedDataAccessService

# 业务服务实现
from core.di import ServiceContainer
from core.di.bootstrap import get_initialized_container

# 技术指标实现
from core.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator
from core.interfaces import (
    ICacheManager,
    IConfigManager,
    IDataIntegrityService,
    IDataManager,
    IDataOrchestrator,
    IDataServiceCoordinator,
    IDataServiceRegistry,
    IDataValidationFramework,
    IGapAnalysisService,
    IIndicatorCalculator,
    INewsDataService,
    IStrategyService,
    IUnifiedDataDownloader,
)
from services.gap_analysis_service import GapAnalysisService
from services.news_data_downloader import NewsDataDownloader

logger = logging.getLogger(__name__)


class AppConfig:
    """应用程序配置类

    负责初始化和配置依赖注入容器，注册所有核心组件。
    """

    def __init__(self, container: ServiceContainer | None = None):
        self._container = container or ServiceContainer()
        self._initialized = False
        self._di_enabled = True  # DI模式开关，默认启用
        self._catalog_di_enabled = True  # Catalog服务DI开关

    def initialize(self, config: dict | None = None) -> None:
        """初始化应用程序配置

        Args:
            config: 配置字典，包含各组件的配置参数
        """
        if self._initialized:
            logger.warning("应用程序已经初始化，跳过重复初始化")
            return

        config = config or {}

        try:
            # 确保编排层已初始化
            self._ensure_orchestration_layer_initialized()

            # 注册配置管理器（最先注册，其他组件可能依赖它）
            self._register_config_manager(config.get("config", {}))

            # 注册缓存管理器
            self._register_cache_managers(config.get("cache", {}))

            # 注册数据管理器
            self._register_data_managers(config.get("data", {}))

            # 注册技术指标计算器
            self._register_indicator_calculators(config.get("indicators", {}))

            # 注册业务服务
            self._register_business_services(config.get("services", {}))

            # 注册命令总线和门面（延迟导入避免循环依赖）
            self._register_command_bus_and_facade(config.get("command_bus", {}))

            # 验证依赖关系
            self._validate_dependencies()

            self._initialized = True
            logger.info("应用程序依赖注入配置初始化完成")

        except Exception as e:
            logger.error(f"应用程序初始化失败: {e}")
            raise

    def enable_di_mode(self, enabled: bool = True) -> None:
        """启用/禁用DI模式

        Args:
            enabled: 是否启用DI模式
        """
        self._di_enabled = enabled
        logger.info(f"DI模式已{'启用' if enabled else '禁用'}")

    def enable_catalog_di(self, enabled: bool = True) -> None:
        """启用/禁用Catalog服务DI模式

        Args:
            enabled: 是否启用Catalog服务DI
        """
        self._catalog_di_enabled = enabled
        logger.info(f"Catalog服务DI已{'启用' if enabled else '禁用'}")

    def register_catalog_services_with_di(self) -> None:
        """使用ServiceContainer注册Catalog相关服务"""
        if not self._di_enabled or not self._catalog_di_enabled:
            logger.debug("DI模式或Catalog DI已禁用，跳过注册")
            return

        try:
            # 延迟导入避免循环依赖
            from core.data.catalog_service import CatalogService
            from core.data.unified_data_access_service import UnifiedDataAccessService
            from services.gap_analysis_service import GapAnalysisService
            from ui.services.catalog_ui_data_service import CatalogUIDataService

            # 注册CatalogService
            if not self._container.is_registered(CatalogService):
                self._container.register(CatalogService, CatalogService)
                logger.debug("已注册CatalogService到DI容器")

            # 注册UnifiedDataAccessService
            if not self._container.is_registered(UnifiedDataAccessService):
                self._container.register(UnifiedDataAccessService, UnifiedDataAccessService)
                logger.debug("已注册UnifiedDataAccessService到DI容器")

            # 注册GapAnalysisService
            if not self._container.is_registered(GapAnalysisService):
                self._container.register(GapAnalysisService, GapAnalysisService)
                logger.debug("已注册GapAnalysisService到DI容器")

            # 注册CatalogUIDataService工厂
            def create_catalog_ui_data_service(container) -> CatalogUIDataService:
                """CatalogUIDataService工厂函数，支持渐进式迁移"""
                # 优先使用统一数据访问服务
                unified_service = None
                catalog_service = None

                try:
                    unified_service = container.resolve(UnifiedDataAccessService)
                except Exception:
                    # 回退到传统CatalogService
                    try:
                        catalog_service = container.resolve(CatalogService)
                    except Exception:
                        from core.di.bootstrap import get_initialized_container
                        from core.interfaces.data_catalog_service import IDataCatalogService

                        di_container = get_initialized_container()
                        catalog_service = di_container.get(IDataCatalogService)

                # 获取Gap分析服务
                try:
                    gap_service = container.resolve(GapAnalysisService)
                except Exception:
                    gap_service = GapAnalysisService()

                return CatalogUIDataService(
                    catalog_service=catalog_service,
                    gap_analysis_service=gap_service,
                    unified_data_service=unified_service,
                )

            self._container.register_factory(CatalogUIDataService, create_catalog_ui_data_service)
            logger.debug("已注册CatalogUIDataService工厂到DI容器")

            logger.info("Catalog服务DI注册完成")

        except Exception as e:
            logger.error(f"注册Catalog服务到DI容器失败: {e}")
            raise

    def get_catalog_service(self) -> CatalogService:
        """获取CatalogService实例（通过DI）"""
        try:
            di_container = get_initialized_container()
            return di_container.get(CatalogService)
        except Exception as e:
            # 如果DI容器中没有注册，返回默认实例
            logger.warning(f"从DI容器获取CatalogService失败，回退到直接实例化: {e}")
            return CatalogService()

    def get_unified_data_access_service(self) -> UnifiedDataAccessService:
        """获取UnifiedDataAccessService实例（通过DI）

        Returns:
            UnifiedDataAccessService: 统一数据访问服务实例
        """
        try:
            di_container = get_initialized_container()
            return di_container.get(UnifiedDataAccessService)
        except Exception:
            # 如果DI容器中没有注册，返回默认实例
            return UnifiedDataAccessService()

    def get_gap_analysis_service(self) -> GapAnalysisService:
        """获取GapAnalysisService实例（通过DI）

        Returns:
            GapAnalysisService实例
        """
        try:
            # 优先通过DI容器获取
            from services.gap_analysis_service import GapAnalysisService

            return self._container.resolve(GapAnalysisService)
        except Exception as e:
            logger.warning(f"通过DI获取GapAnalysisService失败，回退到直接实例化: {e}")

            # 回退到直接实例化
            from services.gap_analysis_service import GapAnalysisService

            return GapAnalysisService()

    @property
    def container(self) -> ServiceContainer:
        """获取DI容器实例"""
        return self._container

    @property
    def is_di_enabled(self) -> bool:
        """检查DI模式是否启用"""
        return self._di_enabled

    @property
    def is_catalog_di_enabled(self) -> bool:
        """检查Catalog服务DI是否启用"""
        return self._catalog_di_enabled

    def _register_config_manager(self, config: dict) -> None:
        """注册配置管理器"""
        self._container.register_instance(IConfigManager, UnifiedConfigManagerV2())
        logger.debug("已注册配置管理器")

    def _register_cache_managers(self, config: dict) -> None:
        """注册缓存管理器"""
        cache_type = config.get("type", "multi_level")

        if cache_type == "memory":
            # 纯内存缓存
            self._container.register_factory(
                ICacheManager,
                lambda container: MemoryCacheManager(
                    max_size=config.get("max_size", 1000),
                    default_ttl=config.get("default_ttl", 3600),
                ),
            )
        elif cache_type == "redis":
            # Redis缓存
            self._container.register_factory(
                ICacheManager,
                lambda container: RedisCacheManager(
                    host=config.get("redis_host", "redis"),
                    port=config.get("redis_port", 6379),
                    db=config.get("redis_db", 0),
                ),
            )
        else:
            # 多级缓存（默认）
            self._container.register_factory(
                ICacheManager,
                lambda container: MultiLevelCacheManager(
                    l1_cache=MemoryCacheManager(),
                    l2_cache=RedisCacheManager(
                        redis_url=f"redis://{config.get('redis', {}).get('host', 'redis')}:"
                        f"{config.get('redis', {}).get('port', 6379)}/"
                        f"{config.get('redis', {}).get('db', 0)}"
                    )
                    if config.get("redis")
                    else None,
                ),
            )

        logger.debug(f"已注册缓存管理器: {cache_type}")

    def _register_data_managers(self, config: dict) -> None:
        """注册数据管理器"""
        data_source = config.get("source", "enhanced")

        if data_source == "loader":
            # 使用DataLoader实现
            self._container.register(IDataManager, DataLoaderImpl)
        else:
            # 使用EnhancedDataManager实现（默认）
            self._container.register(IDataManager, EnhancedDataManagerImpl)

            # 注册UnifiedDataManager类型（EnhancedDataManager的实际类型）
            from core.unified_data_manager import UnifiedDataManager

            self._container.register(UnifiedDataManager, UnifiedDataManager)

        logger.debug(f"已注册数据管理器: {data_source}")

    def _register_indicator_calculators(self, config: dict) -> None:
        """注册技术指标计算器"""
        use_cache = config.get("use_cache", True)

        if use_cache:
            # 使用缓存的指标计算器
            self._container.register_factory(
                IIndicatorCalculator,
                lambda container: CachedIndicatorCalculator(
                    TechnicalIndicatorCalculator(), container.try_resolve(ICacheManager)
                ),
            )
        else:
            # 使用基础指标计算器
            self._container.register(IIndicatorCalculator, TechnicalIndicatorCalculator)

        logger.debug(f"已注册技术指标计算器，缓存: {use_cache}")

    def _register_business_services(self, config: dict) -> None:
        """注册业务服务"""
        try:
            # 延迟导入避免循环依赖
            from core.data.data_integrity_service import DataIntegrityService
            from core.data.data_validation_framework import DataValidationFramework, ValidationLevel
            from services.gap_analysis_service import get_gap_analysis_service
            from services.strategy_generation_service import StrategyGenerationService
            from services.unified_data_downloader import UnifiedDataDownloader

            # 注册统一数据下载器
            self._container.register(IUnifiedDataDownloader, UnifiedDataDownloader)

            # 注册数据完整性服务
            self._container.register(IDataIntegrityService, DataIntegrityService)

            # 注册数据验证框架
            self._container.register(
                IDataValidationFramework, lambda: DataValidationFramework(ValidationLevel.NORMAL)
            )

            # 注册缺口分析服务（使用工厂函数）
            self._container.register(IGapAnalysisService, lambda: get_gap_analysis_service())

            # 注册新的编排层组件
            # 注册服务注册表（使用全局实例）
            self._container.register_instance(IDataServiceRegistry, data_service_registry)

            # 注册数据编排器（使用全局实例）
            self._container.register_instance(IDataOrchestrator, data_orchestrator)

            # 注册数据服务协调器（使用向后兼容适配器）
            self._container.register_instance(
                IDataServiceCoordinator, data_service_coordinator_adapter
            )

            # 注册策略生成服务
            self._container.register(IStrategyService, StrategyGenerationService)

            # 注册新闻数据服务
            self._container.register(INewsDataService, NewsDataDownloader)

            # 注册UI服务层
            self._register_ui_services(config.get("ui", {}))

            logger.debug("已注册业务服务")

        except Exception as e:
            logger.error(f"注册业务服务失败: {e}")
            raise

    def _register_ui_services(self, config: dict) -> None:
        """注册UI服务层

        Args:
            config: UI服务配置字典
        """
        try:
            # 延迟导入避免循环依赖
            from core.data.catalog_service import CatalogService
            from core.data.unified_data_access_service import UnifiedDataAccessService
            from services.gap_analysis_service import GapAnalysisService
            from ui.services.catalog_ui_data_service import CatalogUIDataService

            # 注册CatalogService（如果尚未注册）
            if not self._container.is_registered(CatalogService):
                self._container.register(CatalogService, CatalogService)

            # 注册UnifiedDataAccessService（如果尚未注册）
            if not self._container.is_registered(UnifiedDataAccessService):
                self._container.register(UnifiedDataAccessService, UnifiedDataAccessService)

            # 注册GapAnalysisService（如果尚未注册）
            if not self._container.is_registered(GapAnalysisService):
                self._container.register(GapAnalysisService, GapAnalysisService)

            # 注册CatalogUIDataService，支持渐进式迁移
            def create_catalog_ui_data_service(container) -> CatalogUIDataService:
                """CatalogUIDataService工厂函数，支持渐进式迁移"""
                # 优先使用统一数据访问服务
                unified_service = None
                catalog_service = None

                try:
                    unified_service = container.resolve(UnifiedDataAccessService)
                except Exception:
                    # 回退到传统CatalogService
                    try:
                        catalog_service = container.resolve(CatalogService)
                    except Exception:
                        from core.di.bootstrap import get_initialized_container
                        from core.interfaces.data_catalog_service import IDataCatalogService

                        di_container = get_initialized_container()
                        catalog_service = di_container.get(IDataCatalogService)

                # 获取Gap分析服务
                try:
                    gap_service = container.resolve(GapAnalysisService)
                except Exception:
                    gap_service = GapAnalysisService()

                return CatalogUIDataService(
                    catalog_service=catalog_service,
                    gap_analysis_service=gap_service,
                    unified_data_service=unified_service,
                )

            self._container.register_factory(CatalogUIDataService, create_catalog_ui_data_service)

            logger.debug("已注册UI服务层")

        except Exception as e:
            logger.error(f"注册UI服务失败: {e}")
            raise

    def _register_command_bus_and_facade(self, config: dict) -> None:
        """注册命令总线和数据访问门面

        使用延迟导入避免循环依赖问题。

        Args:
            config: 命令总线配置字典
        """
        try:
            # 延迟导入避免循环依赖
            from core.commands.data_download_commands import (
                COMMAND_FUND_GAP_DOWNLOAD,
                COMMAND_UNIFIED_DOWNLOAD,
            )
            from core.facade.i_data_access_facade import IDataAccessFacade
            from core.interfaces.i_command_bus import ICommandBus, SyncInMemoryCommandBus
            from services.handlers.data_access_facade_impl import create_data_access_facade
            from services.handlers.data_download_handlers import (
                create_fund_gap_download_handler,
                create_unified_download_handler,
            )

            # 注册命令总线实例
            command_bus = SyncInMemoryCommandBus()
            self._container.register_instance(ICommandBus, command_bus)

            # 注册命令处理器到命令总线
            unified_handler = create_unified_download_handler(self._container)
            fund_gap_handler = create_fund_gap_download_handler(self._container)

            command_bus.register_handler(COMMAND_UNIFIED_DOWNLOAD, unified_handler)
            command_bus.register_handler(COMMAND_FUND_GAP_DOWNLOAD, fund_gap_handler)

            # 注册数据访问门面
            facade = create_data_access_facade(command_bus)
            self._container.register_instance(IDataAccessFacade, facade)

            logger.debug("已注册命令总线和数据访问门面")

        except Exception as e:
            logger.error(f"注册命令总线和门面失败: {e}")
            raise

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        errors = self._container.validate_dependencies()
        if errors:
            error_msg = "\n".join(errors)
            raise RuntimeError(f"依赖验证失败:\n{error_msg}")

        logger.debug("依赖关系验证通过")

    def get_container(self) -> ServiceContainer:
        """获取依赖注入容器"""
        return self._container

    def is_initialized(self) -> bool:
        """检查是否已初始化"""
        return self._initialized

    def _ensure_orchestration_layer_initialized(self) -> None:
        """确保编排层已正确初始化"""
        try:
            from core.data.orchestration_globals import (
                get_orchestration_status,
                initialize_orchestration_layer,
            )

            # 检查当前状态
            status = get_orchestration_status()
            if not all(
                [
                    status["registry_initialized"],
                    status["orchestrator_initialized"],
                    status["adapter_initialized"],
                ]
            ):
                logger.info("编排层未完全初始化，正在重新初始化...")
                result = initialize_orchestration_layer()
                if not result["success"]:
                    raise Exception(f"编排层初始化失败: {result.get('error')}")
                logger.info("编排层重新初始化完成")
            else:
                logger.debug("编排层已正确初始化")

        except Exception as e:
            logger.error(f"确保编排层初始化失败: {e}")
            raise

    def reset(self) -> None:
        """重置配置（主要用于测试）"""
        self._container.clear()
        self._initialized = False
        logger.debug("应用程序配置已重置")

    @staticmethod
    def reset_global() -> None:
        """重置全局配置（主要用于测试）"""
        global _global_app_config
        if _global_app_config is not None:
            _global_app_config.reset()
            _global_app_config = None
        # 同时重置全局容器
        from core.di import reset_container

        reset_container()


# 全局应用配置实例
_global_app_config: AppConfig | None = None


def get_app_config() -> AppConfig:
    """获取全局应用配置实例

    Returns:
        全局应用配置实例
    """
    global _global_app_config
    if _global_app_config is None:
        _global_app_config = AppConfig()
    return _global_app_config


def initialize_app(config: dict | None = None) -> None:
    """初始化应用程序

    Args:
        config: 配置字典
    """
    app_config = get_app_config()
    app_config.initialize(config)


def reset_app() -> None:
    """重置应用程序（主要用于测试）"""
    global _global_app_config
    if _global_app_config is not None:
        _global_app_config.reset()
    _global_app_config = None

    # 同时重置全局容器
    from core.di import reset_container

    reset_container()


def _reset_app_config_only() -> None:
    """仅重置应用配置，不重置容器（避免递归调用）"""
    global _global_app_config
    if _global_app_config is not None:
        _global_app_config.reset()
    _global_app_config = None


def get_service(service_type, name: str | None = None):
    """获取服务实例的便捷函数

    Args:
        service_type: 服务类型
        name: 服务名称

    Returns:
        服务实例
    """
    app_config = get_app_config()
    if not app_config.is_initialized():
        # 自动初始化
        app_config.initialize()

    return app_config.get_container().resolve(service_type, name)

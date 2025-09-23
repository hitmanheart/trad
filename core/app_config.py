"""应用程序配置和依赖注入设置

统一管理应用程序的依赖注入配置, 提供组件注册和初始化功能.
"""

import logging

# 配置管理实现
from config.config_manager import ConfigManager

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

# 业务服务实现
from core.di import Container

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
from services.news_data_downloader import NewsDataDownloader

logger = logging.getLogger(__name__)


class AppConfig:
    """应用程序配置类

    负责初始化和配置依赖注入容器, 注册所有核心组件.
    """

    def __init__(self, container: Container | None = None):
        self._container = container or Container()
        self._initialized = False

    def initialize(self, config: dict | None = None) -> None:
        """初始化应用程序配置

        Args:
            config: 配置字典, 包含各组件的配置参数
        """
        if self._initialized:
            # 增强重复初始化日志，提供更多上下文信息
            init_state = self._check_initialization_state()
            logger.info(
                f"应用程序已初始化，跳过重复初始化 - "
                f"容器注册数: {init_state['registrations_count']}, "
                f"单例数: {init_state['singletons_count']}"
            )
            return

        config = config or {}
        logger.info(f"开始初始化应用程序配置，配置项: {list(config.keys())}")

        try:
            # 确保编排层已初始化
            self._ensure_orchestration_layer_initialized()

            # 注册配置管理器（最先注册, 其他组件可能依赖它）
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

    def _check_initialization_state(self) -> dict:
        """检查初始化状态，返回详细信息"""
        return {
            "initialized": self._initialized,
            "registrations_count": len(self._container._registrations),
            "singletons_count": len(self._container._singletons),
            "has_config_manager": "config_manager" in self._container._registrations,
            "has_cache_manager": "cache_manager" in self._container._registrations,
            "has_db_manager": "db_manager" in self._container._registrations,
        }

    def get_initialization_state(self) -> dict:
        """获取当前初始化状态（公开接口）"""
        return self._check_initialization_state()

    def _register_config_manager(self, config: dict) -> None:
        """注册配置管理器"""
        self._container.register_instance(IConfigManager, ConfigManager(), allow_override=True)
        logger.debug("已注册配置管理器，支持覆盖模式")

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
                allow_override=True,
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
                allow_override=True,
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
                allow_override=True,
            )

        logger.debug(f"已注册缓存管理器: {cache_type}")

    def _register_data_managers(self, config: dict) -> None:
        """注册数据管理器"""
        data_source = config.get("source", "enhanced")

        if data_source == "loader":
            # 使用DataLoader实现
            self._container.register(IDataManager, DataLoaderImpl, allow_override=True)
        else:
            # 使用EnhancedDataManager实现（默认）
            self._container.register(IDataManager, EnhancedDataManagerImpl, allow_override=True)

        logger.debug(f"已注册数据管理器: {data_source}")

    def _register_indicator_calculators(self, config: dict) -> None:
        """注册技术指标计算器"""
        use_cache = config.get("use_cache", True)

        if use_cache:
            # 使用缓存的指标计算器
            self._container.register_factory(
                IIndicatorCalculator,
                lambda container: CachedIndicatorCalculator(
                    TechnicalIndicatorCalculator(), container.resolve(ICacheManager)
                ),
                allow_override=True,
            )
        else:
            # 使用基础指标计算器
            self._container.register(
                IIndicatorCalculator, TechnicalIndicatorCalculator, allow_override=True
            )

        logger.debug(f"已注册技术指标计算器, 缓存: {use_cache}")

    def _register_business_services(self, config: dict) -> None:
        """注册业务服务"""
        try:
            # 初始化服务定位器
            from core.service_locator import ServiceLocator

            service_locator = ServiceLocator.get_instance()
            service_locator.set_config(self)

            # 延迟导入避免循环依赖
            from core.data import DataIntegrityService
            from core.services.gap_analysis_service import get_gap_analysis_service
            from infra.persistence.data_validation_framework import (
                DataValidationFramework,
                ValidationLevel,
            )
            from services.unified_data_downloader import UnifiedDataDownloader

            # 注册统一数据下载器
            self._container.register(
                IUnifiedDataDownloader, UnifiedDataDownloader, allow_override=True
            )

            # 注册数据完整性服务
            self._container.register(
                IDataIntegrityService, DataIntegrityService, allow_override=True
            )

            # 注册数据验证框架
            self._container.register(
                IDataValidationFramework,
                lambda: DataValidationFramework(ValidationLevel.NORMAL),
                allow_override=True,
            )

            # 注册缺口分析服务（使用工厂函数）
            self._container.register(
                IGapAnalysisService, lambda: get_gap_analysis_service(), allow_override=True
            )

            # 注册新的编排层组件
            # 注册服务注册表（使用全局实例）
            self._container.register_instance(
                IDataServiceRegistry, data_service_registry, allow_override=True
            )

            # 注册数据编排器（使用全局实例）
            self._container.register_instance(
                IDataOrchestrator, data_orchestrator, allow_override=True
            )

            # 注册数据服务协调器（使用向后兼容适配器）
            self._container.register_instance(
                IDataServiceCoordinator, data_service_coordinator_adapter, allow_override=True
            )

            # 注册策略生成服务（延迟注册，避免循环依赖）
            def _register_strategy_service():
                from core.services.strategy_generation_service import StrategyGenerationService

                return StrategyGenerationService()

            self._container.register(
                IStrategyService, _register_strategy_service, allow_override=True
            )

            # 注册新闻数据服务
            self._container.register(INewsDataService, NewsDataDownloader, allow_override=True)

            logger.debug("已注册业务服务")

        except Exception as e:
            logger.error(f"注册业务服务失败: {e}")
            raise

    def _register_command_bus_and_facade(self, config: dict) -> None:
        """注册命令总线和数据访问门面

        使用延迟导入避免循环依赖问题.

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
            self._container.register_instance(ICommandBus, command_bus, allow_override=True)

            # 注册命令处理器到命令总线
            unified_handler = create_unified_download_handler(self._container)
            fund_gap_handler = create_fund_gap_download_handler(self._container)

            command_bus.register_handler(COMMAND_UNIFIED_DOWNLOAD, unified_handler)
            command_bus.register_handler(COMMAND_FUND_GAP_DOWNLOAD, fund_gap_handler)

            # 注册数据访问门面
            facade = create_data_access_facade(command_bus)
            self._container.register_instance(IDataAccessFacade, facade, allow_override=True)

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

    def get_container(self) -> Container:
        """获取依赖注入容器"""
        return self._container

    def is_initialized(self) -> bool:
        """检查是否已初始化"""
        return self._initialized

    def _ensure_orchestration_layer_initialized(self) -> None:
        """确保编排层已正确初始化"""
        try:
            from infra.persistence.orchestration_globals import (
                get_orchestration_status,
                initialize_orchestration_layer,
            )

            # 检查当前状态
            status = get_orchestration_status()
            components = status.get("components", {})
            if not all(
                [
                    components.get("registry_initialized", False),
                    components.get("orchestrator_initialized", False),
                    components.get("coordinator_initialized", False),  # 修正字段名
                ]
            ):
                logger.info("编排层未完全初始化, 正在重新初始化...")
                result = initialize_orchestration_layer()
                # 检查返回结果的结构，适配迁移状态
                if result.get("status") != "migrated_to_backup" and not result.get(
                    "success", False
                ):
                    raise Exception(
                        f"编排层初始化失败: "
                        f"{result.get('error', result.get('message', '未知错误'))}"
                    )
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
    """仅重置应用配置, 不重置容器（避免递归调用）"""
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

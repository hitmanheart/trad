"""AppConfig - 应用程序配置
统一管理应用程序的依赖注入配置，提供组件注册和初始化功能
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# 业务服务实现
from zinfra.di.dependency_injection_container import Container

# 配置 SSOT：统一以 config.unified_config_v2.config_manager 为唯一入口（可回写）。
from config.unified_config_v2 import config_manager as unified_config_manager
from share.interfaces.i_cache_manager import ICacheManager

# 配置接口以 share/interfaces 为准，避免多份 IConfigManager 脑裂。
from share.interfaces.i_config_manager import IConfigManager
from zinfra.interfaces.i_data_manager import IDataManager

# 数据层实现（延迟容错，避免循环依赖）
try:
    from zinfra.persistence import (
        DataLoaderImpl,
        EnhancedDataManagerImpl,
    )
except Exception:
    DataLoaderImpl = None
    EnhancedDataManagerImpl = None

# 缓存层实现
from zinfra.persistence.cache_strategy_manager import (
    CacheLevel,
    CachePriority,
    CacheStrategy,
    CacheStrategyManager,
    UnifiedCacheManager,
)

_get_cache_strategy_manager: Callable[[], CacheStrategyManager] | None

try:
    from zinfra.persistence.cache_strategy_manager import (
        get_cache_strategy_manager as _imported_get_cache_strategy_manager,
    )
except ImportError:
    _get_cache_strategy_manager = None
else:
    _get_cache_strategy_manager = _imported_get_cache_strategy_manager


def get_cache_strategy_manager() -> CacheStrategyManager | None:
    if _get_cache_strategy_manager is None:
        return None
    return _get_cache_strategy_manager()


# 技术指标实现 - 通过延迟加载避免直接导入zcore
# 技术指标相关导入已迁移到service_bootstrap.py
# 保留导入以维持向后兼容性，但设为None
try:
    # 这些导入已迁移到service_bootstrap.py中的延迟导入
    # from zcore.algorithms.indicators import (
    #     CachedIndicatorCalculator,
    #     TechnicalIndicatorCalculator
    # )
    # from zcore.interfaces.i_indicator_calculator import IIndicatorCalculator
    CachedIndicatorCalculator = None
    TechnicalIndicatorCalculator = None
    IIndicatorCalculator = None
except ImportError:
    CachedIndicatorCalculator = None
    TechnicalIndicatorCalculator = None
    IIndicatorCalculator = None

# 业务服务 - 通过延迟加载避免直接导入zservices
# try:
#     from zservices.data.news_data_downloader import NewsDataDownloader
# except ImportError:
#     NewsDataDownloader = None

logger = logging.getLogger(__name__)


class AppConfig:
    """应用程序配置类

    负责初始化和配置依赖注入容器，注册所有核心组件
    """

    def __init__(self, container: Container | None = None):
        self._container = container or Container()
        self._initialized = False

    def initialize(self, config: dict | None = None) -> None:
        """初始化应用程序配置

        Args:
            config: 配置字典，包含各组件的配置参数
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

            # 注册配置管理器 - 最先注册，其他组件可能依赖
            self._register_config_manager(config.get("config", {}))

            # 注册缓存管理器
            self._register_cache_managers(config.get("cache", {}))

            # 注册数据管理器
            self._register_data_managers(config.get("data", {}))

            # 注册技术指标计算器
            self._register_indicator_calculators(config.get("indicators", {}))

            # 注册业务服务
            self._register_business_services(config.get("services", {}))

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
            "registrations_count": len(getattr(self._container, "_registrations", {})),
            "singletons_count": len(getattr(self._container, "_singletons", {})),
            "has_config_manager": hasattr(self._container, "_registrations")
            and "config_manager" in getattr(self._container, "_registrations", {}),
            "has_cache_manager": hasattr(self._container, "_registrations")
            and "cache_manager" in getattr(self._container, "_registrations", {}),
        }

    def get_initialization_state(self) -> dict:
        """获取当前初始化状态（公开接口）"""
        return self._check_initialization_state()

    def _register_config_manager(self, config: dict) -> None:
        """注册配置管理器"""
        _ = config  # SSOT 由 unified_config_manager 内部负责加载/环境变量覆盖。
        self._container.register_instance(
            IConfigManager,
            unified_config_manager,
            allow_override=True,
        )
        logger.debug("已注册配置管理器（SSOT: config.unified_config_v2.config_manager）")

    def _register_cache_managers(self, config: dict) -> None:
        """注册缓存管理器"""
        cache_type = config.get("type", "multi_level")

        if cache_type == "memory":
            # 纯内存缓存
            memory_strategy = CacheStrategy(
                name="memory_cache",
                ttl_seconds=config.get("default_ttl", 3600),
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.HIGH,
                max_size=config.get("max_size", 1000),
            )
            self._container.register_factory(
                ICacheManager,
                lambda container: UnifiedCacheManager(memory_strategy),
                allow_override=True,
            )
        elif cache_type == "redis":
            # Redis缓存
            redis_strategy = CacheStrategy(
                name="redis_cache",
                ttl_seconds=config.get("default_ttl", 3600),
                level=CacheLevel.DISTRIBUTED,
                priority=CachePriority.HIGH,
                max_size=config.get("max_size", 10000),
            )
            self._container.register_factory(
                ICacheManager,
                lambda container: UnifiedCacheManager(redis_strategy),
                allow_override=True,
            )
        else:
            # 使用统一缓存策略管理器
            cache_strategy_manager = get_cache_strategy_manager()
            if cache_strategy_manager:
                self._container.register_factory(
                    ICacheManager,
                    lambda container: cache_strategy_manager.get_cache_manager("multi_level"),
                    allow_override=True,
                )
        logger.debug(f"已注册缓存管理器: {cache_type}")

    def _register_data_managers(self, config: dict) -> None:
        """注册数据管理器"""
        data_source = config.get("source", "enhanced")

        if data_source == "loader" and DataLoaderImpl:
            # 使用DataLoader实现
            self._container.register(IDataManager, DataLoaderImpl, allow_override=True)
        elif EnhancedDataManagerImpl:
            # 使用EnhancedDataManager实现（默认）
            self._container.register(IDataManager, EnhancedDataManagerImpl, allow_override=True)
        else:
            logger.warning("未找到可用的数据管理器实现，跳过注册")
        logger.debug(f"已注册数据管理器: {data_source}")

    def _register_indicator_calculators(self, config: dict) -> None:
        """注册技术指标计算器 - 已迁移到service_bootstrap.py"""
        # 技术指标计算器注册逻辑已迁移到 zinfra/di/service_bootstrap.py
        # 保留此方法以维持向后兼容性，但不执行任何操作
        logger.debug("技术指标计算器注册已迁移到service_bootstrap.py")

    def _register_business_services(self, config: dict) -> None:
        """注册业务服务"""
        try:
            # 初始化服务定位器
            from zinfra.di.service_locator import get_service_locator

            service_locator = get_service_locator()
            service_locator.set_config(self)

            # 注册新闻数据下载器
            # if NewsDataDownloader:
            #     self._container.register("news_data_downloader", NewsDataDownloader)
            #     logger.debug("已注册新闻数据下载器")

        except ImportError as e:
            logger.warning(f"业务服务注册失败，可能缺少依赖: {e}")

    def _ensure_orchestration_layer_initialized(self) -> None:
        """确保编排层已初始化"""
        try:
            # 检查编排层是否已初始化
            from zinfra.di.orchestration_layer import OrchestrationLayer

            if not OrchestrationLayer.is_initialized():
                OrchestrationLayer.initialize()
                logger.debug("编排层已初始化")
        except ImportError:
            logger.debug("编排层未找到，跳过初始化")

    def _validate_dependencies(self) -> None:
        """验证依赖关系 - 基本的依赖验证"""
        try:
            # 检查关键依赖是否已注册
            if not self._container.is_registered(IConfigManager):
                logger.warning("配置管理器未注册，可能影响其他组件")

            if not self._container.is_registered(ICacheManager):
                logger.warning("缓存管理器未注册，可能影响性能")

            if not self._container.is_registered(IDataManager):
                logger.warning("数据管理器未注册，可能影响数据访问")

        except Exception as e:
            logger.warning(f"依赖验证失败: {e}")

    def get_container(self) -> Container:
        """获取依赖注入容器"""
        if not self._initialized:
            # 兼容旧口径：在未显式初始化时自动进行最小初始化，确保返回容器而非直接抛错
            logger.info("应用程序未初始化，触发默认初始化以返回容器（兼容口径）")
            self.initialize({})
        return self._container

    def is_initialized(self) -> bool:
        """检查应用程序是否已初始化"""
        return self._initialized

    def reset(self) -> None:
        """重置应用程序配置，清除所有注册的服务和单例实例"""
        self._container.reset()
        self._initialized = False
        logger.info("应用程序配置已重置")

    def get_service(self, service_type: type) -> object:
        """获取服务实例的便捷函数"""
        if not self._initialized:
            raise RuntimeError("应用程序未初始化")
        return self._container.resolve(service_type)


# 全局应用配置实例
_app_config: AppConfig | None = None


def get_app_config() -> AppConfig:
    """获取全局应用配置实例"""
    global _app_config
    if _app_config is None:
        _app_config = AppConfig()
    return _app_config


def initialize_app(config: dict | None = None) -> AppConfig:
    """初始化应用程序"""
    app_config = get_app_config()
    app_config.initialize(config)
    return app_config


def reset_app() -> None:
    """重置应用程序"""
    global _app_config
    if _app_config:
        _app_config.reset()
        _app_config = None


"""应用配置模块

提供应用程序配置数据结构和配置管理功能。
包含配置类定义、验证和转换工具。
"""


@dataclass
class DatabaseConfig:
    """数据库配置

    定义数据库连接和配置参数。
    """

    host: str = "localhost"
    port: int = 5432
    database: str = "app_db"
    username: str = "postgres"
    password: str = "password"
    pool_size: int = 10
    max_overflow: int = 20
    timeout: int = 30

    def get_connection_string(self) -> str:
        """获取数据库连接字符串

        Returns:
            str: 连接字符串
        """
        return (
            f"postgresql://{self.username}:{self.password}@{self.host}:{self.port}/{self.database}"
        )


@dataclass
class CacheConfig:
    """缓存配置

    定义缓存相关的配置参数。
    """

    enabled: bool = True
    backend: str = "redis"
    host: str = "localhost"
    port: int = 6379
    password: str | None = None
    database: int = 0
    default_timeout: int = 300
    key_prefix: str = "app:"

    def get_redis_url(self) -> str:
        """获取Redis连接URL

        Returns:
            str: Redis连接URL
        """
        if self.password:
            return f"redis://:{self.password}@{self.host}:{self.port}/{self.database}"
        else:
            return f"redis://{self.host}:{self.port}/{self.database}"


@dataclass
class LoggingConfig:
    """日志配置

    定义日志记录相关的配置参数。
    """

    level: str = "INFO"
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    file_path: str | None = None
    max_file_size: int = 10 * 1024 * 1024  # 10MB
    backup_count: int = 5
    enable_console: bool = True
    enable_file: bool = False


@dataclass
class SecurityConfig:
    """安全配置

    定义安全相关的配置参数。
    """

    secret_key: str = "your-secret-key-here"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:3000"])
    rate_limit_requests: int = 100
    rate_limit_window: int = 3600  # 1小时


@dataclass
class APIConfig:
    """API配置

    定义API相关的配置参数。
    """

    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    reload: bool = False
    workers: int = 1
    title: str = "Application API"
    version: str = "1.0.0"
    description: str = "Application API Description"
    docs_url: str = "/docs"
    redoc_url: str = "/redoc"


@dataclass
class MonitoringConfig:
    """监控配置

    定义监控相关的配置参数。
    """

    enabled: bool = True
    metrics_port: int = 9090
    health_check_path: str = "/health"
    metrics_path: str = "/metrics"
    enable_tracing: bool = False
    tracing_sample_rate: float = 0.1


@dataclass
class ExternalServiceConfig:
    """外部服务配置

    定义外部服务相关的配置参数。
    """

    service_a_url: str = "https://api.service-a.com"
    service_a_timeout: int = 30
    service_a_retries: int = 3

    service_b_url: str = "https://api.service-b.com"
    service_b_timeout: int = 60
    service_b_retries: int = 5


@dataclass
class ApplicationConfig:
    """应用配置

    定义应用程序的完整配置结构。
    """

    environment: str = "development"
    debug: bool = False

    # 子配置
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    api: APIConfig = field(default_factory=APIConfig)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    external_services: ExternalServiceConfig = field(default_factory=ExternalServiceConfig)

    # 自定义配置
    custom: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> bool:
        """验证配置

        Returns:
            bool: 配置是否有效
        """
        # 环境验证
        if self.environment not in ["development", "testing", "production"]:
            return False

        # 数据库配置验证
        if not self.database.host or not self.database.database:
            return False

        # API配置验证
        if self.api.port < 1 or self.api.port > 65535:
            return False

        # 安全配置验证
        if len(self.security.secret_key) < 32:
            return False

        return True

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式

        Returns:
            Dict[str, Any]: 配置字典
        """
        return {
            "environment": self.environment,
            "debug": self.debug,
            "database": {
                "host": self.database.host,
                "port": self.database.port,
                "database": self.database.database,
                "username": self.database.username,
                "password": self.database.password,
                "pool_size": self.database.pool_size,
                "max_overflow": self.database.max_overflow,
                "timeout": self.database.timeout,
            },
            "cache": {
                "enabled": self.cache.enabled,
                "backend": self.cache.backend,
                "host": self.cache.host,
                "port": self.cache.port,
                "password": self.cache.password,
                "database": self.cache.database,
                "default_timeout": self.cache.default_timeout,
                "key_prefix": self.cache.key_prefix,
            },
            "logging": {
                "level": self.logging.level,
                "format": self.logging.format,
                "file_path": self.logging.file_path,
                "max_file_size": self.logging.max_file_size,
                "backup_count": self.logging.backup_count,
                "enable_console": self.logging.enable_console,
                "enable_file": self.logging.enable_file,
            },
            "security": {
                "secret_key": self.security.secret_key,
                "algorithm": self.security.algorithm,
                "access_token_expire_minutes": self.security.access_token_expire_minutes,
                "refresh_token_expire_days": self.security.refresh_token_expire_days,
                "cors_origins": self.security.cors_origins,
                "rate_limit_requests": self.security.rate_limit_requests,
                "rate_limit_window": self.security.rate_limit_window,
            },
            "api": {
                "host": self.api.host,
                "port": self.api.port,
                "debug": self.api.debug,
                "reload": self.api.reload,
                "workers": self.api.workers,
                "title": self.api.title,
                "version": self.api.version,
                "description": self.api.description,
                "docs_url": self.api.docs_url,
                "redoc_url": self.api.redoc_url,
            },
            "monitoring": {
                "enabled": self.monitoring.enabled,
                "metrics_port": self.monitoring.metrics_port,
                "health_check_path": self.monitoring.health_check_path,
                "metrics_path": self.monitoring.metrics_path,
                "enable_tracing": self.monitoring.enable_tracing,
                "tracing_sample_rate": self.monitoring.tracing_sample_rate,
            },
            "external_services": {
                "service_a_url": self.external_services.service_a_url,
                "service_a_timeout": self.external_services.service_a_timeout,
                "service_a_retries": self.external_services.service_a_retries,
                "service_b_url": self.external_services.service_b_url,
                "service_b_timeout": self.external_services.service_b_timeout,
                "service_b_retries": self.external_services.service_b_retries,
            },
            "custom": self.custom,
        }

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> "ApplicationConfig":
        """从字典创建配置实例

        Args:
            config_dict: 配置字典

        Returns:
            ApplicationConfig: 配置实例
        """
        # 提取基础配置
        environment = config_dict.get("environment", "development")
        debug = config_dict.get("debug", False)

        # 创建子配置实例
        database_config = DatabaseConfig(**config_dict.get("database", {}))
        cache_config = CacheConfig(**config_dict.get("cache", {}))
        logging_config = LoggingConfig(**config_dict.get("logging", {}))
        security_config = SecurityConfig(**config_dict.get("security", {}))
        api_config = APIConfig(**config_dict.get("api", {}))
        monitoring_config = MonitoringConfig(**config_dict.get("monitoring", {}))
        external_services_config = ExternalServiceConfig(**config_dict.get("external_services", {}))

        # 自定义配置
        custom_config = config_dict.get("custom", {})

        return cls(
            environment=environment,
            debug=debug,
            database=database_config,
            cache=cache_config,
            logging=logging_config,
            security=security_config,
            api=api_config,
            monitoring=monitoring_config,
            external_services=external_services_config,
            custom=custom_config,
        )


def create_default_config() -> ApplicationConfig:
    """创建默认配置

    Returns:
        ApplicationConfig: 默认配置实例
    """
    return ApplicationConfig()


def create_production_config() -> ApplicationConfig:
    """创建生产环境配置

    Returns:
        ApplicationConfig: 生产环境配置实例
    """
    config = ApplicationConfig()
    config.environment = "production"
    config.debug = False
    config.api.debug = False
    config.api.reload = False
    config.api.workers = 4
    config.monitoring.enabled = True
    config.logging.level = "WARNING"

    return config


def create_development_config() -> ApplicationConfig:
    """创建开发环境配置

    Returns:
        ApplicationConfig: 开发环境配置实例
    """
    config = ApplicationConfig()
    config.environment = "development"
    config.debug = True
    config.api.debug = True
    config.api.reload = True
    config.api.workers = 1
    config.monitoring.enabled = True
    config.logging.level = "DEBUG"

    return config


def create_testing_config() -> ApplicationConfig:
    """创建测试环境配置

    Returns:
        ApplicationConfig: 测试环境配置实例
    """
    config = ApplicationConfig()
    config.environment = "testing"
    config.debug = True
    config.api.debug = False
    config.api.reload = False
    config.api.workers = 1
    config.monitoring.enabled = False
    config.logging.level = "INFO"

    # 测试数据库配置
    config.database.database = "test_db"
    config.cache.database = 1

    return config

"""应用启动引导模块

提供应用启动和初始化的统一入口, 演示服务注册架构的使�?
"""

import logging
from typing import Any, TypeVar

from zinfra.interfaces.i_indicator_calculator import IIndicatorCalculator
from zinfra.interfaces.i_strategy_service import IStrategyService

from config.unified_config_v2 import UnifiedConfigManagerV2
from zcore.kernel import ConfigurationError, ValidationError
from zinfra.interfaces.i_cache_manager import ICacheManager
from zinfra.interfaces.i_config_manager import IConfigManager
from zinfra.interfaces.i_data_manager import IDataManager
from zinfra.registry import ServiceRegistry, create_service_registry

logger = logging.getLogger(__name__)

T = TypeVar("T")


class AppBootstrap:
    """应用启动引导�?
    负责应用的启动、配置加载和服务初始�?
    """

    def __init__(self):
        self._service_registry: ServiceRegistry | None = None
        self._config_manager = UnifiedConfigManagerV2()
        self._initialized = False

    def initialize(self, config: dict[str, Any] | None = None) -> None:
        """初始化应�?
        Args:
            config: 配置字典
        """
        if self._initialized:
            logger.info("应用已初始化, 跳过重复初始�?)
            return

        try:
            # 创建服务注册�?            self._service_registry = create_service_registry()

            # 注册配置管理器（最先注册）
            self._register_config_manager(config or {})

            # 注册核心服务
            self._register_core_services()

            # 注册业务服务
            self._register_business_services()

            # 验证依赖关系
            self._validate_dependencies()

            # 初始化关键服�?            self._initialize_critical_services()

            self._initialized = True
            logger.info("应用初始化完�?)

        except Exception as e:
            logger.error(f"应用初始化失�? {e}")
            raise

    def _register_config_manager(self, config: dict[str, Any]) -> None:
        """注册配置管理�?""
        # 合并配置
        if config:
            for key, value in config.items():
                self._config_manager.set(key, value)

        self._service_registry.register_service(IConfigManager, instance=self._config_manager)

        logger.debug("已注册配置管理器")

    def _register_core_services(self) -> None:
        """注册核心服务"""
        # 注册缓存管理�?        self._register_cache_managers()

        logger.debug("核心服务注册完成")

    def _register_cache_managers(self) -> None:
        """注册缓存管理�?""
        from zinfra.cache import MemoryCacheManager, MultiLevelCacheManager, RedisCacheManager

        cache_config = self._config_manager.get_config("cache", {})
        cache_type = cache_config.get("type", "multi_level")

        if cache_type == "memory":
            # 纯内存缓�?            cache_manager = MemoryCacheManager(
                max_size=cache_config.get("max_size", 1000),
                default_ttl=cache_config.get("default_ttl", 3600),
            )
        elif cache_type == "redis":
            # Redis缓存
            cache_manager = RedisCacheManager(
                host=cache_config.get("redis_host", "redis"),
                port=cache_config.get("redis_port", 6379),
                db=cache_config.get("redis_db", 0),
            )
        else:
            # 多级缓存(默认)
            redis_config = cache_config.get("redis", {})
            l2_cache = None
            if redis_config:
                l2_cache = RedisCacheManager(
                    redis_url=f"redis://{redis_config.get('host', 'redis')}:"
                    f"{redis_config.get('port', 6379)}/"
                    f"{redis_config.get('db', 0)}"
                )

            cache_manager = MultiLevelCacheManager(l1_cache=MemoryCacheManager(), l2_cache=l2_cache)

        self._service_registry.register_service(ICacheManager, instance=cache_manager)

        logger.debug(f"已注册缓存管理器: {cache_type}")

    def _register_business_services(self) -> None:
        """注册业务服务"""
        try:
            # 延迟导入避免循环依赖
            from zservices.services.strategy_generation_service import StrategyGenerationService

            from zcore.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator
            from zinfra.persistence import EnhancedDataManagerImpl

            # 注册数据管理�?            self._service_registry.register_service(IDataManager, EnhancedDataManagerImpl)

            # 注册技术指标计算器
            indicators_config = self._config_manager.get_config("indicators", {})
            use_cache = indicators_config.get("use_cache", True)

            if use_cache:

                def create_cached_calculator(registry):
                    base_calculator = TechnicalIndicatorCalculator()
                    cache_manager = registry.resolve_service(ICacheManager)
                    return CachedIndicatorCalculator(base_calculator, cache_manager)

                self._service_registry.register_service(
                    IIndicatorCalculator, factory=create_cached_calculator
                )
            else:
                self._service_registry.register_service(
                    IIndicatorCalculator, TechnicalIndicatorCalculator
                )

            # 注册策略生成服务
            self._service_registry.register_service(IStrategyService, StrategyGenerationService)

            logger.debug("业务服务注册完成")

        except Exception as e:
            logger.error(f"业务服务注册失败: {e}")
            raise

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        errors = self._service_registry.validate_dependencies()
        if errors:
            error_msg = "\n".join(errors)
            raise ValidationError(f"依赖验证失败:\n{error_msg}")

        logger.debug("依赖关系验证通过")

    def _initialize_critical_services(self) -> None:
        """初始化关键服�?""
        try:
            # 初始化关键服�?            critical_services = [ICacheManager, IConfigManager]

            for service_type in critical_services:
                self._service_registry.resolve_service(service_type)
                logger.debug(f"已初始化关键服务: {service_type.__name__}")

        except Exception as e:
            logger.error(f"关键服务初始化失�? {e}")
            raise

    def get_service(self, service_type: type[T], name: str | None = None) -> T:
        """获取服务实例

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务实例
        """
        if not self._initialized:
            raise ConfigurationError("应用未初始化")

        return self._service_registry.resolve_service(service_type, name)

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置�?
        Args:
            key: 配置�?            default: 默认�?
        Returns:
            配置�?        """
        if not self._initialized:
            raise ConfigurationError("应用未初始化")

        return self._config_manager.get(key, default)

    def reset(self) -> None:
        """重置应用状�?""
        self._service_registry = None
        self._initialized = False
        logger.info("应用状态已重置")


# 全局应用启动器实�?_global_bootstrap: AppBootstrap | None = None


def get_app_bootstrap() -> AppBootstrap:
    """获取全局应用启动器实�?    Returns:
        应用启动器实�?    """
    global _global_bootstrap
    if _global_bootstrap is None:
        _global_bootstrap = AppBootstrap()
    return _global_bootstrap


def initialize_app(config: dict[str, Any] | None = None) -> None:
    """初始化应�?    Args:
        config: 应用配置
    """
    bootstrap = get_app_bootstrap()
    bootstrap.initialize(config)


def get_service(service_type: type[T], name: str | None = None) -> T:
    """获取服务实例的便捷函�?    Args:
        service_type: 服务类型
        name: 服务名称

    Returns:
        服务实例
    """
    bootstrap = get_app_bootstrap()
    return bootstrap.get_service(service_type, name)


def get_config(key: str, default: Any = None) -> Any:
    """获取配置值的便捷函数

    Args:
        key: 配置�?        default: 默认�?    Returns:
        配置�?    """
    bootstrap = get_app_bootstrap()
    return bootstrap.get_config(key, default)


def reset_app() -> None:
    """重置应用状�?""
    global _global_bootstrap
    if _global_bootstrap is not None:
        _global_bootstrap.reset()
    _global_bootstrap = None

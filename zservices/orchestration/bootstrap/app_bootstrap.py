"""
应用启动引导模块
提供应用启动和初始化的统一入口，演示服务注册架构的使用"""

import logging
from logging import Logger
from typing import Any, TypeVar

from zinfra.di.registry import ServiceRegistry, create_service_registry

from config.unified_config_v2 import config_manager as unified_config_manager
from zcore.domain.kernel.exceptions import KernelConfigurationError
from zcore.interfaces import (
    ICacheManager,
    IConfigManager,
    IDataManager,
    IIndicatorCalculator,
    IStrategyService,
)

logger: Logger = logging.getLogger(__name__)
T = TypeVar("T")


class AppBootstrap:
    """应用启动引导器
    负责应用的启动、配置加载和服务初始化"""

    def __init__(self):
        self._service_registry: ServiceRegistry | None = None
        self._config_manager = unified_config_manager
        self._initialized = False

    def _get_service_registry(self) -> ServiceRegistry:
        if self._service_registry is None:
            raise KernelConfigurationError("服务注册器未初始化")
        return self._service_registry

    def initialize(self, config: dict[str, Any] | None = None) -> None:
        """
        初始化应用
        Args:
            config: 配置字典
        """
        if self._initialized:
            logger.info("应用已初始化，跳过重复初始化")
            return
        try:
            # 创建服务注册器
            self._service_registry = create_service_registry()
            # 注册配置管理器（最先注册）
            self._register_config_manager(config or {})
            # 注册核心服务
            self._register_core_services()
            # 注册业务服务
            self._register_business_services()
            # 验证依赖关系
            self._validate_dependencies()
            # 初始化关键服务
            self._initialize_critical_services()
            self._initialized = True
            logger.info("应用初始化完成")
        except Exception as e:
            logger.error(f"应用初始化失败: {e}")
            raise

    def _register_config_manager(self, config: dict[str, Any]) -> None:
        """注册配置管理器"""
        # 合并配置
        if config:
            for key, value in config.items():
                self._config_manager.set(key, value)
        self._get_service_registry().register_service(IConfigManager, instance=self._config_manager)
        logger.debug("已注册配置管理器")

    def _register_core_services(self) -> None:
        """注册核心服务"""
        # 注册缓存管理器
        self._register_cache_managers()
        logger.debug("核心服务注册完成")

    def _register_cache_managers(self) -> None:
        """注册缓存管理器"""
        from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager

        # 使用统一缓存策略管理器
        cache_strategy_manager = get_cache_strategy_manager()
        # 获取默认缓存管理器实例
        cache_manager = cache_strategy_manager.get_cache_manager("default")
        # 注册缓存管理器到服务注册器
        self._get_service_registry().register_service(ICacheManager, instance=cache_manager)
        logger.debug("已注册统一缓存管理器")

    def _register_business_services(self) -> None:
        """注册业务服务"""
        try:
            # 延迟导入避免循环依赖
            from zservices.strategy.strategy_generation_service import StrategyGenerationService

            from zcore.algorithms.indicators import (
                CachedIndicatorCalculator,
                TechnicalIndicatorCalculator,
            )
            from zinfra.persistence import EnhancedDataManagerImpl

            # 注册数据管理器
            self._get_service_registry().register_service(IDataManager, EnhancedDataManagerImpl)
            # 注册技术指标计算器
            indicators_config = self._config_manager.get_config("indicators", {})
            use_cache = indicators_config.get("use_cache", True)
            if use_cache:

                def create_cached_calculator(registry):
                    base_calculator = TechnicalIndicatorCalculator()
                    cache_manager = registry.resolve_service(ICacheManager)
                    return CachedIndicatorCalculator(base_calculator, cache_manager)

                self._get_service_registry().register_service(
                    IIndicatorCalculator,
                    factory=create_cached_calculator,
                )
            else:
                self._get_service_registry().register_service(
                    IIndicatorCalculator,
                    TechnicalIndicatorCalculator,
                )
            # 注册策略生成服务
            self._get_service_registry().register_service(IStrategyService, StrategyGenerationService)
            logger.debug("业务服务注册完成")
        except Exception as e:
            logger.error(f"业务服务注册失败: {e}")
            raise

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        errors = self._get_service_registry().validate_dependencies()
        if errors:
            error_msg = "\n".join(errors)
            logger.error(f"依赖验证失败:\n{error_msg}")
        logger.debug("依赖关系验证通过")

    def _initialize_critical_services(self) -> None:
        """初始化关键服务"""
        try:
            # 初始化关键服务
            critical_services = [ICacheManager, IConfigManager]
            for service_type in critical_services:
                self._get_service_registry().resolve_service(service_type)
                logger.debug(f"已初始化关键服务: {service_type.__name__}")
        except Exception as e:
            logger.error(f"关键服务初始化失败: {e}")
            raise

    def get_service(self, service_type: type[T], name: str | None = None) -> T:
        """
        获取服务实例

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务实例
        """
        if not self._initialized:
            raise KernelConfigurationError("应用未初始化")
        return self._get_service_registry().resolve_service(service_type, name)

    def get_config(self, key: str, default: Any = None) -> Any:
        """
        获取配置值
        Args:
            key: 配置键
            default: 默认值
        Returns:
            配置值
        """
        if not self._initialized:
            raise KernelConfigurationError("应用未初始化")
        return self._config_manager.get(key, default)

    def reset(self) -> None:
        """重置应用状态"""
        self._service_registry = None
        self._initialized = False
        logger.info("应用状态已重置")


# 全局应用启动器实例
_global_bootstrap: AppBootstrap | None = None


def get_app_bootstrap() -> AppBootstrap:
    """获取全局应用启动器实例
    Returns:
        应用启动器实例
    """
    global _global_bootstrap
    if _global_bootstrap is None:
        _global_bootstrap = AppBootstrap()
    return _global_bootstrap


def initialize_app(config: dict[str, Any] | None = None) -> None:
    """初始化应用
    Args:
        config: 应用配置
    """
    bootstrap = get_app_bootstrap()
    bootstrap.initialize(config)


def get_service(service_type: type[T], name: str | None = None) -> T:
    """获取服务实例的便捷函数
    Args:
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
        key: 配置键
        default: 默认值
    Returns:
        配置值
    """
    bootstrap = get_app_bootstrap()
    return bootstrap.get_config(key, default)


def reset_app() -> None:
    """重置应用状态"""
    global _global_bootstrap
    if _global_bootstrap is not None:
        _global_bootstrap.reset()
    _global_bootstrap = None

"""应用程序配置和依赖注入设置
统一管理应用程序的依赖注入配置，提供组件注册和初始化功能。
"""

import logging

# 配置管理实现
from config.config_manager import ConfigManager

# 接口类型定义 - 通过字符串引用避免直接导入
# 这些接口将通过DI容器动态解析，避免分层架构违规
# 业务服务实现
from zinfra.di import Container

# 数据层实现
from zinfra.persistence import (
    DataLoaderImpl,
    EnhancedDataManagerImpl,
    data_orchestrator,
    data_service_coordinator as data_service_coordinator_adapter,
    data_service_registry,
)
from zinfra.persistence.cache_strategy_manager import CacheStrategyManager

try:
    from zcore.algorithms.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator
except Exception:
    CachedIndicatorCalculator = None  # 兼容测试 patch：即便依赖缺失也保留符号
    TechnicalIndicatorCalculator = None

logger = logging.getLogger(__name__)


class AppConfig:
    """应用程序配置器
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

            # 注册配置管理器（最先注册，其他组件可能依赖它）
            self._register_config_manager(config.get("config", {}))

            # 注册缓存管理器
            self._register_cache_managers(config.get("cache", {}))

            # 注册数据管理器
            self._register_data_managers(config.get("data", {}))

            # 注册技术指标计算器（使用延迟导入避免架构违规）
            self._register_indicator_calculators(config.get("indicators", {}))

            # 使用service_bootstrap注册业务服务，避免架构违规
            self._register_services_via_bootstrap()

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
        self._container.register_instance("IConfigManager", ConfigManager(), allow_override=True)
        logger.debug("已注册配置管理器，支持覆盖模式")

    def _register_cache_managers(self, config: dict) -> None:
        """注册缓存管理器"""
        cache_type = config.get("type", "default")

        # 创建缓存策略管理器
        cache_strategy_manager = CacheStrategyManager()

        # 注册缓存策略管理器工厂
        self._container.register_factory(
            "ICacheManager",
            lambda container: cache_strategy_manager.get_cache_manager(cache_type) or
                            cache_strategy_manager.get_cache_manager("default"),
            allow_override=True,
        )

        logger.debug(f"已注册统一缓存管理器: {cache_type}")

    def _register_data_managers(self, config: dict) -> None:
        """注册数据管理器"""
        # 注册数据加载器
        self._container.register_factory(
            "IDataLoader",
            lambda container: DataLoaderImpl(
                cache_manager=container.resolve("ICacheManager"),
                config_manager=container.resolve("IConfigManager"),
            ),
            allow_override=True,
        )

        # 注册增强数据管理器
        self._container.register_factory(
            "IDataManager",
            lambda container: EnhancedDataManagerImpl(
                data_loader=container.resolve("IDataLoader"),
                cache_manager=container.resolve("ICacheManager"),
            ),
            allow_override=True,
        )

        logger.debug("已注册数据管理器")

    def _register_indicator_calculators(self, config: dict) -> None:
        """注册技术指标计算器（兼容旧初始化路径）"""
        if not TechnicalIndicatorCalculator:
            logger.warning("技术指标计算器依赖缺失，跳过注册")
            return

        cache_enabled = config.get("cache_enabled", True)
        cache_ttl = config.get("cache_ttl", 3600)
        cache_dir = config.get("cache_dir", "cache/indicators")

        def _factory(container: Container):
            base_calc = TechnicalIndicatorCalculator(
                data_manager=container.resolve("IDataManager"),
                cache_dir=cache_dir,
                enable_cache=cache_enabled,
            )
            if cache_enabled and CachedIndicatorCalculator:
                return CachedIndicatorCalculator(
                    base_calc,
                    cache_manager=container.resolve("ICacheManager"),
                    cache_ttl=cache_ttl,
                    enable_cache=cache_enabled,
                )
            return base_calc

        self._container.register_factory(
            "IIndicatorCalculator",
            _factory,
            allow_override=True,
        )

        logger.debug("已注册技术指标计算器（兼容路径）")

    def _register_indicator_services(self, config: dict) -> None:
        """兼容旧方法名：委托到 _register_indicator_calculators"""
        self._register_indicator_calculators(config)

    def _register_services_via_bootstrap(self) -> None:
        """使用service_bootstrap注册业务服务，避免架构违规"""
        try:
            from zinfra.di.service_bootstrap import ServiceBootstrap

            # 创建bootstrap实例并注册迁移的服务
            bootstrap = ServiceBootstrap(self._container)
            bootstrap._register_migrated_services()

            logger.debug("已通过service_bootstrap注册业务服务")

        except Exception as e:
            logger.error(f"通过service_bootstrap注册服务失败: {e}")
            raise

    def _register_business_services(self, config: dict) -> None:
        """注册业务服务（legacy 测试/迁移期入口）。

        说明：
        - 该方法主要用于兼容旧测试与旧初始化流程中的调用点；
        - 真实业务服务注册由 `_register_services_via_bootstrap()` 统一完成；
        - 此处仅负责将 AppConfig 注入到 ServiceLocator，避免测试依赖的契约断裂。
        """
        _ = config  # 迁移期保留签名，避免旧调用方/测试传参报错
        from zinfra.di.service_locator import ServiceLocator

        locator = ServiceLocator.get_instance()
        locator.set_config(self)

    def _ensure_orchestration_layer_initialized(self) -> None:
        """确保编排层已初始化"""
        try:
            # 注册编排层组件（这些是zinfra层的组件，不违反架构）
            self._container.register_instance(
                "IDataServiceRegistry", data_service_registry, allow_override=True
            )
            self._container.register_instance(
                "IDataOrchestrator", data_orchestrator, allow_override=True
            )
            self._container.register_instance(
                "IDataServiceCoordinator", data_service_coordinator_adapter, allow_override=True
            )

            logger.debug("编排层初始化完成")

        except Exception as e:
            logger.error(f"编排层初始化失败: {e}")
            raise

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        try:
            # 优先使用容器自带的依赖验证（测试也依赖该行为）
            validate_dependencies = getattr(self._container, "validate_dependencies", None)
            if callable(validate_dependencies):
                missing = validate_dependencies()
                if missing:
                    logger.warning(f"缺少以下服务: {missing}")
                    raise RuntimeError(f"Missing required services: {missing}")
                logger.debug("依赖关系验证通过")
                return

            # 回退：当容器缺少 validate_dependencies 时，做最小 fail-fast 校验
            required_services = [
                "IConfigManager",
                "ICacheManager",
                "IDataManager",
                "IIndicatorCalculator",
            ]

            missing_services: list[str] = []
            for service in required_services:
                try:
                    self._container.resolve(service)
                except Exception:
                    missing_services.append(service)

            if missing_services:
                logger.warning(f"缺少以下服务: {missing_services}")
                raise RuntimeError(f"Missing required services: {missing_services}")

            logger.debug("依赖关系验证通过")

        except Exception as e:
            logger.error(f"依赖验证失败: {e}")
            raise

    def get_container(self) -> Container:
        """获取DI容器实例"""
        return self._container

    def get_service(self, service_name: str):
        """获取服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例

        Raises:
            ValueError: 应用程序未初始化时抛出
        """
        if not self._initialized:
            raise ValueError("应用程序未初始化，请先调用initialize() 方法")

        try:
            return self._container.resolve(service_name)
        except Exception as e:
            logger.error(f"获取服务 {service_name} 失败: {e}")
            raise

    def is_initialized(self) -> bool:
        """检查应用程序是否已初始化"""
        return self._initialized

    def reset(self) -> None:
        """重置应用程序配置

        清除所有注册的服务和单例实例，将初始化状态重置为False。
        主要用于测试场景。
        """
        logger.info("重置应用程序配置")
        self._container.clear()
        self._initialized = False
        logger.debug("应用程序配置重置完成")


# 全局应用配置实例
_app_config: AppConfig | None = None


def get_app_config() -> AppConfig:
    """获取全局应用配置实例

    Returns:
        AppConfig: 全局应用配置实例
    """
    global _app_config
    if _app_config is None:
        _app_config = AppConfig()
    return _app_config


def initialize_app(config: dict | None = None) -> AppConfig:
    """初始化应用程序
    Args:
        config: 配置字典

    Returns:
        AppConfig: 初始化后的应用配置实例
    """
    app_config = get_app_config()
    app_config.initialize(config)
    return app_config


def get_service(service_name: str):
    """获取服务实例的便捷函数
    Args:
        service_name: 服务名称

    Returns:
        服务实例
    """
    return get_app_config().get_service(service_name)


def reset_app() -> None:
    """重置应用程序配置

    清除全局应用配置实例，主要用于测试场景。
    """
    global _app_config
    if _app_config:
        _app_config.reset()
    _app_config = None
    logger.info("全局应用配置已重置")


def _reset_app_config_only() -> None:
    """仅重置应用配置实例（不清除容器）

    用于特定的测试场景，需要保持容器状态但重置配置。
    """
    global _app_config
    if _app_config:
        _app_config._initialized = False
    logger.debug("应用配置实例已重置（保持容器状态）")

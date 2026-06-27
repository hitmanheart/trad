"""应用程序配置和依赖注入设置
统一管理应用程序的依赖注入配置，提供组件注册和初始化功能。
"""

import logging

# 配置管理实现（SSOT: config.unified_config_v2）
from config.unified_config_v2 import config_manager as unified_config_manager

# 接口类型定义 - 通过字符串引用避免直接导入
# 这些接口将通过DI容器动态解析，避免分层架构违规
# 业务服务实现
from zinfra.di import Container

# 数据层实现
from zinfra.persistence import (
    DataLoaderImpl,
    EnhancedDataManagerImpl,
)
from zinfra.persistence.cache_strategy_manager import CacheStrategyManager

logger = logging.getLogger(__name__)

_CONFIG_MANAGER_ALIASES = ("IConfigManager", "config_manager")
_CACHE_MANAGER_ALIASES = ("ICacheManager", "cache_manager")
_DATA_MANAGER_ALIASES = ("IDataManager", "db_manager")


class AppConfig:
    """应用程序配置器
    负责初始化和配置依赖注入容器，注册所有核心组件
    """

    def __init__(self, container: Container | None = None) -> None:
        self._container = container or Container.get_instance()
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
                "应用程序已初始化，跳过重复初始化 - 容器注册数: %s, 单例数: %s",
                init_state["registrations_count"],
                init_state["singletons_count"],
            )
            return

        config = config or {}
        logger.info("开始初始化应用程序配置，配置项: %s", list(config.keys()))

        try:
            # 确保编排层已初始化
            self._ensure_orchestration_layer_initialized()

            # 注册配置管理器（最先注册，其他组件可能依赖它）
            self._register_config_manager(config.get("config", {}))

            # 注册缓存管理器
            self._register_cache_managers(config.get("cache", {}))

            # 注册数据管理器
            self._register_data_managers(config.get("data", {}))

            self._register_cross_layer_services(config)

            # 使用service_bootstrap注册业务服务，避免架构违规
            self._register_services_via_bootstrap()

            # 验证依赖关系
            self._validate_dependencies()

            self._initialized = True
            logger.info("应用程序依赖注入配置初始化完成")

        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("应用程序初始化失败: %s", e)
            raise

    def _check_initialization_state(self) -> dict:
        """检查初始化状态，返回详细信息"""
        diagnostics = self._get_container_diagnostics()
        return {
            "initialized": self._initialized,
            "registrations_count": diagnostics["registrations_count"],
            "singletons_count": diagnostics["singletons_count"],
            "has_config_manager": self._has_any_registration(*_CONFIG_MANAGER_ALIASES),
            "has_cache_manager": self._has_any_registration(*_CACHE_MANAGER_ALIASES),
            "has_db_manager": self._has_any_registration(*_DATA_MANAGER_ALIASES),
        }

    def _get_container_diagnostics(self) -> dict:
        """通过公开接口获取容器诊断信息。"""
        get_diagnostics = getattr(self._container, "get_diagnostics", None)
        if callable(get_diagnostics):
            diagnostics = get_diagnostics()
            return {
                "registrations_count": diagnostics.get("registrations_count", 0),
                "singletons_count": diagnostics.get("singletons_count", 0),
            }

        get_registrations = getattr(self._container, "get_registrations", None)
        if callable(get_registrations):
            registrations = get_registrations()
            return {
                "registrations_count": len(registrations),
                "singletons_count": 0,
            }

        return {
            "registrations_count": 0,
            "singletons_count": 0,
        }

    def _has_any_registration(self, *service_names: str) -> bool:
        """通过公开接口判断关键服务是否已注册。"""
        has_service = getattr(self._container, "has", None)
        if callable(has_service):
            return any(has_service(service_name) for service_name in service_names)

        get_registrations = getattr(self._container, "get_registrations", None)
        if callable(get_registrations):
            registrations = get_registrations()
            registration_names = {reg.get("interface") for reg in registrations}
            return any(service_name in registration_names for service_name in service_names)

        return False

    def get_initialization_state(self) -> dict:
        """获取当前初始化状态（公开接口）"""
        return self._check_initialization_state()

    def _register_config_manager(self, config: dict) -> None:
        """注册配置管理器"""
        self._container.register_instance(
            "IConfigManager",
            unified_config_manager,
            allow_override=True,
        )
        logger.debug("已注册配置管理器，支持覆盖模式")

    def _register_cache_managers(self, config: dict) -> None:
        """注册缓存管理器"""
        cache_type = config.get("type", "default")

        # 创建缓存策略管理器
        cache_strategy_manager = CacheStrategyManager()

        # 注册缓存策略管理器工厂
        self._container.register_factory(
            "ICacheManager",
            lambda container: cache_strategy_manager.get_cache_manager(cache_type)
            or cache_strategy_manager.get_cache_manager("default"),
            allow_override=True,
        )

        logger.debug("已注册统一缓存管理器: %s", cache_type)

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
        try:
            from bootstrap_app_services import register_indicator_calculator

            register_indicator_calculator(self._container, config)
            logger.debug("已注册技术指标计算器（通过组合根模块）")
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.warning("技术指标计算器注册失败，跳过注册: %s", e)
            return

    def _register_market_env_judge(self) -> None:
        """注册市场环境判断服务（组合根入口）。"""
        try:
            from bootstrap_app_services import register_market_env_judge

            register_market_env_judge(self._container)
            logger.debug("已注册市场环境判断服务（通过组合根模块）")
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.warning("market_env_judge_service registration failed: %s", e)

    def _register_cross_layer_services(self, config: dict) -> None:
        """集中注册需要组合根装配的跨层服务。"""
        self._register_indicator_calculators(config.get("indicators", {}))
        self._register_market_env_judge()

    def _register_services_via_bootstrap(self) -> None:
        """使用service_bootstrap注册业务服务，避免架构违规"""
        try:
            from zinfra.di.service_bootstrap import ServiceBootstrap

            # 创建bootstrap实例并注册迁移的服务
            bootstrap = ServiceBootstrap(self._container)
            bootstrap.register_migrated_services()

            logger.debug("已通过service_bootstrap注册业务服务")

        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("通过service_bootstrap注册服务失败: %s", e)
            raise

    def _ensure_orchestration_layer_initialized(self) -> None:
        """确保编排层已初始化（当前阶段：不再注册历史的 None 全局占位符）。"""
        # 历史上 zinfra.persistence.orchestration_globals 提供了 data_orchestrator /
        # data_service_registry / data_service_coordinator 的全局占位符，但它们实际为 None，
        # 且仓库内没有消费者依赖它们提供业务能力（只会造成"看起来有服务，实际上没有"的误导）。
        # 因此这里改为 no-op，保留方法以兼容初始化流程与调用点。
        logger.debug("编排层初始化：skipped（legacy global placeholders removed）")

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        try:
            # 优先使用容器自带的依赖验证（测试也依赖该行为）
            validate_dependencies = getattr(self._container, "validate_dependencies", None)
            if callable(validate_dependencies):
                missing = validate_dependencies()
                if missing:
                    logger.warning("缺少以下服务: %s", missing)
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
                except (RuntimeError, ValueError, KeyError, AttributeError):
                    missing_services.append(service)

            if missing_services:
                logger.warning("缺少以下服务: %s", missing_services)
                raise RuntimeError(f"Missing required services: {missing_services}")

            logger.debug("依赖关系验证通过")

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("依赖验证失败: %s", e)
            raise

    def get_container(self) -> Container:
        """获取DI容器实例"""
        return self._container

    def get_service(self, service_name: str) -> object:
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
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("获取服务 %s 失败: %s", service_name, e)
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


class _AppConfigHolder:
    app_config: AppConfig | None = None


_APP_CONFIG_HOLDER = _AppConfigHolder()


def get_app_config() -> AppConfig:
    """获取全局应用配置实例

    Returns:
        AppConfig: 全局应用配置实例
    """
    if _APP_CONFIG_HOLDER.app_config is None:
        _APP_CONFIG_HOLDER.app_config = AppConfig()
    return _APP_CONFIG_HOLDER.app_config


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


def get_service(service_name: str) -> object:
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
    if _APP_CONFIG_HOLDER.app_config:
        _APP_CONFIG_HOLDER.app_config.reset()
    _APP_CONFIG_HOLDER.app_config = None
    logger.info("全局应用配置已重置")


def _reset_app_config_only() -> None:
    """仅重置应用配置实例（不清除容器）

    用于特定的测试场景，需要保持容器状态但重置配置。
    """
    if _APP_CONFIG_HOLDER.app_config:
        _APP_CONFIG_HOLDER.app_config._initialized = False  # noqa: SLF001
    logger.debug("应用配置实例已重置（保持容器状态）")

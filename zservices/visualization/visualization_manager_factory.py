"""可视化管理器工厂模块

提供可视化管理器的单例创建和配置管理。
"""

import logging
from collections.abc import Callable, Mapping
from threading import RLock
from typing import TYPE_CHECKING, Protocol, cast

from zcore.rules.governance.service_base import _AuditServiceLike

if TYPE_CHECKING:
    from zinfra.base.factory_base import SingletonFactory

    from .visualization_manager import VisualizationManager
else:
    from zinfra.base.factory_base import SingletonFactory

    VisualizationManager = None

JsonDict = dict[str, object]


class _ConfigManagerLike(Protocol):
    def get_config(self, key: str = "", default: object | None = None) -> object: ...


class _VisualizationManagerLike(Protocol):
    manager_name: str

    def cleanup(self) -> None: ...


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


class VisualizationManagerFactory(SingletonFactory["VisualizationManager"]):
    """可视化管理器工厂

    继承自SingletonFactory，提供可视化管理器的单例创建，支持：
    - 配置驱动的管理器初始化
    - 依赖注入和配置管理
    - 管理器实例的生命周期管理
    """

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        logger: logging.Logger | None = None,
        *,
        audit_service: _AuditServiceLike | None = None,
    ) -> None:
        super().__init__(name=self.__class__.__name__, config=dict(config or {}), logger=logger)
        self.logger = self._logger
        self._audit_service = audit_service

        from .visualization_manager import VisualizationManager

        self.register("default", VisualizationManager)

    def get_or_create_instance(
        self,
        key: str,
        create_if_not_exists: bool = True,
        **kwargs: object,
    ) -> "VisualizationManager | None":
        """获取或创建指定 key 的可视化管理器实例。"""
        if key in self._instances:
            return self._instances[key]
        if not create_if_not_exists:
            return None

        instance = self.create(key, **kwargs)
        self._instances[key] = instance
        return instance

    def _get_or_create_instance(
        self, key: str, create_if_not_exists: bool = True, **kwargs: object
    ) -> "VisualizationManager | None":
        """Backward-compatible private alias for legacy callers."""
        return self.get_or_create_instance(key, create_if_not_exists, **kwargs)

    def create(self, key: str, *args: object, **kwargs: object) -> "VisualizationManager":
        if key != "default":
            raise ValueError(f"Unsupported instance key: {key}")

        raw_provided_config = kwargs.get("config")
        provided_config = raw_provided_config if isinstance(raw_provided_config, dict) else None
        loaded_config: JsonDict | None = None
        if provided_config is None:
            loaded_config = self.get_manager_config()
            config_for_validation = loaded_config or self._get_default_manager_config()
        else:
            config_for_validation = provided_config

        if not self.validate_manager_config(config_for_validation):
            self._logger.error("VisualizationManager config validation failed")

        if provided_config is None:
            kwargs["config"] = loaded_config or None

        return self._create_instance(**kwargs)

    def get_config(self, key: str, default: object = None) -> object:
        """获取配置值
        Args:
            key: 配置键
            default: 默认值
        Returns:
            配置值
        """
        if not hasattr(self, "_config") or self._config is None:
            return default
        return self._config.get(key, default)

    def _create_instance(self, **kwargs: object) -> "VisualizationManager":
        """创建可视化管理器实例

        Args:
            **kwargs: 创建参数，支持：
                - config: 直接配置字典
                - config_manager: 配置管理器实例
                - 其他初始化参数
        Returns:
            可视化管理器实例

        Raises:
            Exception: 创建失败时抛出异常

        """
        from .visualization_manager import VisualizationManager

        try:
            # 获取配置
            raw_config = kwargs.get("config")
            config = raw_config if isinstance(raw_config, dict) else None
            raw_config_manager = kwargs.get("config_manager")
            config_manager = cast(_ConfigManagerLike | None, raw_config_manager)

            # 如果有外部配置管理器且未显式提供配置，优先向配置管理器拉取
            if (
                config is None
                and config_manager is not None
                and hasattr(config_manager, "get_config")
            ):
                try:
                    loaded = config_manager.get_config("visualization_manager", None)
                    config = _dict_value(loaded) if isinstance(loaded, dict) else None
                except (RuntimeError, TypeError, ValueError, AttributeError):
                    config = None
            # 如果仍然没有配置，尝试从工厂配置获取
            if config is None and hasattr(self, "_config"):
                config = self.get_manager_config()

            # 创建可视化管理器实例
            manager_ctor = cast(Callable[..., VisualizationManager], VisualizationManager)
            manager = manager_ctor(
                config=config,
                config_manager=config_manager,
                audit_service=cast(
                    _AuditServiceLike | None,
                    kwargs.get("audit_service", self._audit_service),
                ),
                **{
                    k: v
                    for k, v in kwargs.items()
                    if k not in ["config", "config_manager", "audit_service"]
                },
            )

            self._logger.info(
                "可视化管理器创建成功",
                extra={
                    "factory_name": self.__class__.__name__,
                    "manager_name": manager.manager_name,
                    "has_config": config is not None,
                    "has_config_manager": config_manager is not None,
                },
            )

            return manager

        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("创建可视化管理器失败: %s", e)
            raise

    def get_manager_config(self) -> JsonDict:
        """获取管理器配置

        Returns:
            JsonDict: 管理器配置

        """
        base = getattr(self, "_config", None)
        if isinstance(base, dict):
            loaded = base.get("visualization_manager")
            if isinstance(loaded, dict):
                return _dict_value(loaded)
        return {}

    def validate_manager_config(self, config: Mapping[str, object]) -> bool:
        """验证管理器配置
        Args:
            config: 要验证的配置

        Returns:
            bool: 配置是否有效

        """
        try:
            # 基本配置验证
            if not isinstance(config, dict):
                return False

            required_keys = [
                "service_config",
                "performance_monitoring",
                "health_check",
                "cache_management",
            ]
            for key in required_keys:
                if key not in config:
                    self._logger.warning("缺少必需的配置项: %s", key)
                    return False

            service_config = config.get("service_config")
            perf = config.get("performance_monitoring")
            health = config.get("health_check")
            cache = config.get("cache_management")

            if not isinstance(service_config, dict):
                return False
            if (
                not isinstance(perf, dict)
                or not isinstance(health, dict)
                or not isinstance(cache, dict)
            ):
                return False

            enabled = perf.get("enabled", True)
            metrics_interval = perf.get("metrics_interval", 60)
            if not isinstance(enabled, bool) or not isinstance(metrics_interval, (int, float)):
                return False

            health_enabled = health.get("enabled", True)
            check_interval = health.get("check_interval", 30)
            if not isinstance(health_enabled, bool) or not isinstance(check_interval, (int, float)):
                return False

            auto_cleanup = cache.get("auto_cleanup", True)
            cleanup_interval = cache.get("cleanup_interval", 300)
            if not isinstance(auto_cleanup, bool) or not isinstance(cleanup_interval, (int, float)):
                return False

            return True
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("配置验证失败: %s", e)
            return False

    def reset_manager(self, clear_cache: bool = True) -> None:
        """重置管理器

        Args:
            clear_cache: 是否清理缓存

        """
        try:
            # Reset cached manager instances created by this factory.
            if clear_cache:
                for instance in list(getattr(self, "_instances", {}).values()):
                    cleanup = getattr(instance, "cleanup", None)
                    if callable(cleanup):
                        cleanup()

            if clear_cache:
                # 清理相关缓存
                self._logger.info("清理管理器相关缓存")

            self.clear_instances()
            self._logger.info("管理器重置完成")
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("管理器重置失败: %s", e)
            raise

    def _get_default_manager_config(self) -> JsonDict:
        """获取默认管理器配置
        Returns:
            JsonDict: 默认配置
        """
        return {
            "service_config": {
                "auto_initialize": True,
                "retry_attempts": 3,
                "timeout_seconds": 30,
            },
            "performance_monitoring": {
                "enabled": True,
                "metrics_interval": 60,
                "alert_thresholds": {
                    "response_time": 5.0,
                    "error_rate": 0.05,
                },
            },
            "health_check": {
                "enabled": True,
                "check_interval": 30,
                "failure_threshold": 3,
            },
            "cache_management": {
                "enabled": True,
                "cleanup_interval": 300,
                "max_cache_size": 1000,
            },
        }


_visualization_manager_factory_lock = RLock()
VISUALIZATION_MANAGER_FACTORY_KEY = "zservices.visualization.VisualizationManagerFactory"
_configured_visualization_manager_factory: VisualizationManagerFactory | None = None


def configure_visualization_manager_factory(factory: VisualizationManagerFactory) -> None:
    """由组合根配置 Container 所有的 presentation factory compatibility facade。"""
    global _configured_visualization_manager_factory

    with _visualization_manager_factory_lock:
        _configured_visualization_manager_factory = factory


# 便捷函数
def get_visualization_manager_factory() -> "VisualizationManagerFactory":
    """返回由组合根配置的 presentation factory，不访问 Container。"""
    with _visualization_manager_factory_lock:
        if _configured_visualization_manager_factory is not None:
            return _configured_visualization_manager_factory
    raise RuntimeError(
        "VisualizationManagerFactory 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


def reset_visualization_manager_factory_for_tests() -> None:
    """重置 compatibility facade，仅供测试隔离使用。"""
    global _configured_visualization_manager_factory

    with _visualization_manager_factory_lock:
        if _configured_visualization_manager_factory is not None:
            _configured_visualization_manager_factory.reset_manager()
        _configured_visualization_manager_factory = VisualizationManagerFactory()


def get_visualization_manager(
    config: Mapping[str, object] | None = None,
    config_manager: object | None = None,
    *,
    create_if_not_exists: bool = True,
    **kwargs: object,
) -> "VisualizationManager":
    """获取可视化管理器实例

    Args:
        config: 直接配置字典
        config_manager: 配置管理器实例
        **kwargs: 其他初始化参数
    Returns:
        可视化管理器实例

    """
    factory = get_visualization_manager_factory()
    manager = factory.get_or_create_instance(
        "default",
        create_if_not_exists=create_if_not_exists,
        config=config,
        config_manager=config_manager,
        **kwargs,
    )
    # 确保返回正确的类型
    if VisualizationManager is not None and not isinstance(manager, VisualizationManager):
        raise TypeError(f"Expected VisualizationManager, got {type(manager)}")
    if manager is None:
        raise RuntimeError("VisualizationManagerFactory returned None for default manager")
    return manager

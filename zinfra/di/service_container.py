"""Service container implementation for dependency injection."""

from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from zinfra.di.container import Container

# 导入LifecycleScope枚举
from zinfra.di.container import LifecycleScope


class ServiceContainer:
    """Service container for dependency injection with service lifecycle management."""

    def __init__(self, container: Container):
        """Initialize with base container."""
        self.container = container
        self._service_instances: dict[str, Any] = {}
        self._service_factories: dict[str, Callable[[], Any]] = {}
        self._service_scopes: dict[str, LifecycleScope] = {}

    def register_service(
        self,
        service_name: str,
        factory: Callable[[], Any],
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
    ) -> None:
        """Register a service with specified lifecycle scope."""
        self._service_factories[service_name] = factory
        self._service_scopes[service_name] = scope

        # 如果scope是SINGLETON，立即创建实例
        if scope == LifecycleScope.SINGLETON:
            self._service_instances[service_name] = factory()

    def get_service(self, service_name: str) -> object:
        """Get service instance based on lifecycle scope."""
        if service_name not in self._service_factories:
            raise ValueError(f"Service '{service_name}' not registered")

        scope = self._service_scopes[service_name]

        if scope == LifecycleScope.SINGLETON:
            # 单例模式：返回已创建的实例
            if service_name not in self._service_instances:
                self._service_instances[service_name] = self._service_factories[service_name]()
            return self._service_instances[service_name]

        elif scope == LifecycleScope.TRANSIENT:
            # 瞬态模式：每次创建新实例
            return self._service_factories[service_name]()

        elif scope == LifecycleScope.SCOPED:
            # 作用域模式：在当前作用域内保持单例
            # 这里简化实现，使用全局单例
            if service_name not in self._service_instances:
                self._service_instances[service_name] = self._service_factories[service_name]()
            return self._service_instances[service_name]

        else:
            raise ValueError(f"Unknown lifecycle scope: {scope}")

    def has_service(self, service_name: str) -> bool:
        """Check if service is registered."""
        return service_name in self._service_factories

    def get_service_scope(self, service_name: str) -> LifecycleScope:
        """Get service lifecycle scope."""
        if service_name not in self._service_scopes:
            raise ValueError(f"Service '{service_name}' not registered")
        return self._service_scopes[service_name]

    def get_registered_services(self) -> list[str]:
        """Get list of all registered service names."""
        return list(self._service_factories.keys())

    def clear_instances(self) -> None:
        """Clear all service instances (useful for testing)."""
        self._service_instances.clear()

    def dispose_service(self, service_name: str) -> None:
        """Dispose a specific service instance."""
        if service_name in self._service_instances:
            # 如果服务有dispose方法，调用它
            instance = self._service_instances[service_name]
            if hasattr(instance, "dispose") and callable(instance.dispose):
                instance.dispose()
            del self._service_instances[service_name]

    def dispose_all(self) -> None:
        """Dispose all service instances."""
        for service_name in list(self._service_instances.keys()):
            self.dispose_service(service_name)

    def register_singleton(self, service_name: str, factory: Callable[[], Any]) -> None:
        """Register a singleton service."""
        self.register_service(service_name, factory, LifecycleScope.SINGLETON)

    def register_transient(self, service_name: str, factory: Callable[[], Any]) -> None:
        """Register a transient service."""
        self.register_service(service_name, factory, LifecycleScope.TRANSIENT)

    def register_scoped(self, service_name: str, factory: Callable[[], Any]) -> None:
        """Register a scoped service."""
        self.register_service(service_name, factory, LifecycleScope.SCOPED)

    def register_instance(self, service_name: str, instance: object) -> None:
        """Register a service instance directly."""
        self._service_instances[service_name] = instance
        self._service_factories[service_name] = lambda: instance
        self._service_scopes[service_name] = LifecycleScope.SINGLETON

    def get_service_info(self, service_name: str) -> dict[str, Any]:
        """Get detailed information about a service."""
        if service_name not in self._service_factories:
            raise ValueError(f"Service '{service_name}' not registered")

        info = {
            "name": service_name,
            "scope": self._service_scopes[service_name].value,
            "factory": self._service_factories[service_name],
            "is_instantiated": service_name in self._service_instances,
        }

        if service_name in self._service_instances:
            info["instance"] = self._service_instances[service_name]
            info["instance_type"] = type(self._service_instances[service_name]).__name__

        return info

    def validate_service_registration(self) -> dict[str, Any]:
        """Validate all service registrations."""
        singleton_services = 0
        transient_services = 0
        scoped_services = 0
        validation_errors: list[str] = []

        for service_name, scope in self._service_scopes.items():
            if scope == LifecycleScope.SINGLETON:
                singleton_services += 1
                # 验证单例服务是否已实例化
                if service_name not in self._service_instances:
                    validation_errors.append(f"Singleton service '{service_name}' not instantiated")
            elif scope == LifecycleScope.TRANSIENT:
                transient_services += 1
            elif scope == LifecycleScope.SCOPED:
                scoped_services += 1

        return {
            "total_services": len(self._service_factories),
            "singleton_services": singleton_services,
            "transient_services": transient_services,
            "scoped_services": scoped_services,
            "instantiated_services": len(self._service_instances),
            "validation_errors": validation_errors,
        }

    def create_child_container(self) -> ServiceContainer:
        """Create a child container with shared registrations but separate instances."""
        child = ServiceContainer(self.container)

        # 复制工厂和范围配置
        child._service_factories = self._service_factories.copy()
        child._service_scopes = self._service_scopes.copy()

        # 不复制实例，子容器有自己的实例管理
        child._service_instances = {}

        return child

    def __enter__(self) -> ServiceContainer:
        """Context manager entry."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Context manager exit - dispose all services."""
        self.dispose_all()


# 全局服务容器实例
_global_service_container: ServiceContainer | None = None


def get_service_container() -> ServiceContainer:
    """Get the global service container instance."""
    global _global_service_container
    if _global_service_container is None:
        from zinfra.di.container import Container

        base_container = Container.get_instance()
        _global_service_container = ServiceContainer(base_container)
    return _global_service_container


def set_service_container(container: ServiceContainer) -> None:
    """Set the global service container instance."""
    global _global_service_container
    _global_service_container = container


def reset_service_container() -> None:
    """Reset the global service container instance."""
    global _global_service_container
    _global_service_container = None


def create_service_container(container: Container) -> ServiceContainer:
    """Create a new service container with the given base container."""
    return ServiceContainer(container)


def register_core_services(service_container: ServiceContainer) -> None:
    """Register core services to the service container."""
    # 注册配置管理器
    from config.unified_config_v2 import config_manager

    service_container.register_instance("IConfigManager", config_manager)

    # 注册缓存管理器（如果存在）
    try:
        from zinfra.persistence.cache_strategy_manager import (
            CacheLevel,
            CachePriority,
            CacheStrategy,
            UnifiedCacheManager,
        )

        # 创建默认缓存策略
        default_strategy = CacheStrategy(
            name="default_cache",
            ttl_seconds=3600,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
            max_size=1000,
        )
        # 注册缓存管理器
        service_container.register_singleton(
            "ICacheManager", lambda: UnifiedCacheManager(default_strategy)
        )
    except ImportError:
        pass

    # 注册数据管理器（如果存在）
    try:
        from zinfra.persistence.data_manager import DataManager

        service_container.register_singleton("IDataManager", DataManager)
    except ImportError:
        pass

    # 注册其他核心服务...
    # 这里可以根据需要添加更多核心服务的注册


def bootstrap_service_container() -> ServiceContainer:
    """Bootstrap the service container with all core services."""
    from zinfra.di.container import Container

    base_container = Container.get_instance()
    service_container = ServiceContainer(base_container)

    # 注册核心服务
    register_core_services(service_container)

    return service_container

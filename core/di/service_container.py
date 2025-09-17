"""服务依赖注入容器

提供统一的服务依赖管理和注入能力，支持渐进式迁移。
"""

import logging
from typing import Any, TypeVar

T = TypeVar("T")


class ServiceContainer:
    """服务依赖注入容器

    管理服务实例的创建、注册和依赖注入。
    """

    def __init__(self):
        self._services: dict[str, Any] = {}
        self._factories: dict[str, callable] = {}
        self._singletons: dict[str, Any] = {}
        self.logger = logging.getLogger(__name__)

    def register_singleton(
        self, interface: type[T], implementation: type[T], name: str = None
    ) -> None:
        """注册单例服务

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称（可选）
        """
        service_name = name or (
            interface.__name__ if hasattr(interface, "__name__") else str(interface)
        )

        def factory():
            if service_name not in self._singletons:
                self._singletons[service_name] = implementation()
                self.logger.debug(f"创建单例服务: {service_name}")
            return self._singletons[service_name]

        self._factories[service_name] = factory
        self.logger.info(f"注册单例服务: {service_name} -> {implementation.__name__}")

    def register_transient(
        self, interface: type[T], implementation: type[T], name: str = None
    ) -> None:
        """注册瞬态服务

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称（可选）
        """
        service_name = name or (
            interface.__name__ if hasattr(interface, "__name__") else str(interface)
        )

        def factory():
            if callable(implementation) and not isinstance(implementation, type):
                # 如果是工厂函数，传递容器参数
                try:
                    # 尝试传递容器参数
                    instance = implementation(self)
                except TypeError:
                    # 如果不需要参数，直接调用
                    instance = implementation()
            else:
                # 如果是类，实例化
                instance = implementation()
            self.logger.debug(f"创建瞬态服务: {service_name}")
            return instance

        self._factories[service_name] = factory
        impl_name = (
            implementation.__name__ if hasattr(implementation, "__name__") else str(implementation)
        )
        self.logger.info(f"注册瞬态服务: {service_name} -> {impl_name}")

    def register_instance(self, interface: type[T], instance: T, name: str = None) -> None:
        """注册服务实例

        Args:
            interface: 服务接口类型
            instance: 服务实例
            name: 服务名称（可选）
        """
        service_name = name or (
            interface.__name__ if hasattr(interface, "__name__") else str(interface)
        )
        self._services[service_name] = instance
        self.logger.info(f"注册服务实例: {service_name}")

    def get(self, interface: type[T], name: str = None) -> T | None:
        """获取服务实例

        Args:
            interface: 服务接口类型
            name: 服务名称（可选）

        Returns:
            服务实例或None
        """
        service_name = name or interface.__name__

        # 优先返回已注册的实例
        if service_name in self._services:
            return self._services[service_name]

        # 使用工厂方法创建实例
        if service_name in self._factories:
            return self._factories[service_name]()

        self.logger.warning(f"未找到服务: {service_name}")
        return None

    def has(self, interface: type[T], name: str = None) -> bool:
        """检查是否存在服务

        Args:
            interface: 服务接口类型
            name: 服务名称（可选）

        Returns:
            是否存在服务
        """
        service_name = name or interface.__name__
        return service_name in self._services or service_name in self._factories

    def register_factory(
        self, interface: type[T], factory: callable, name: str = None
    ) -> "ServiceContainer":
        """注册工厂函数

        Args:
            interface: 服务接口类型
            factory: 工厂函数
            name: 服务名称（可选）

        Returns:
            容器实例（支持链式调用）
        """
        service_name = name or interface.__name__

        def wrapper():
            try:
                # 尝试传递容器参数
                return factory(self)
            except TypeError:
                # 如果不需要参数，直接调用
                return factory()

        self._factories[service_name] = wrapper
        self.logger.info(f"注册工厂函数: {service_name}")
        return self

    def register(
        self, interface: type[T], implementation: type[T], name: str = None
    ) -> "ServiceContainer":
        """注册服务（默认单例）

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称（可选）

        Returns:
            容器实例（支持链式调用）
        """
        self.register_singleton(interface, implementation, name)
        return self

    def resolve(self, interface: type[T], name: str = None) -> T:
        """解析服务实例

        Args:
            interface: 服务接口类型
            name: 服务名称（可选）

        Returns:
            服务实例

        Raises:
            RuntimeError: 当服务未找到时
        """
        instance = self.get(interface, name)
        if instance is None:
            service_name = name or interface.__name__
            raise RuntimeError(f"无法解析服务: {service_name}")
        return instance

    def is_registered(self, interface: type[T], name: str = None) -> bool:
        """检查服务是否已注册

        Args:
            interface: 服务接口类型
            name: 服务名称（可选）

        Returns:
            是否已注册
        """
        return self.has(interface, name)

    def try_resolve(self, interface: type, name: str = None) -> any:
        """尝试解析服务，如果失败返回None"""
        try:
            return self.get(interface, name)
        except RuntimeError:
            return None

    def get_registrations(self, interface: type = None) -> list[dict]:
        """获取注册信息"""
        registrations = []

        # 从单例服务获取注册信息
        for service_name, instance in self._services.items():
            if interface is None or service_name == getattr(interface, "__name__", str(interface)):
                registrations.append(
                    {
                        "interface": service_name,
                        "implementation": type(instance).__name__,
                        "scope": "singleton",
                        "name": service_name,
                        "is_instance": True,
                        "has_factory": False,
                    }
                )

        # 从工厂函数获取注册信息
        for service_name, _factory in self._factories.items():
            if interface is None or service_name == getattr(interface, "__name__", str(interface)):
                registrations.append(
                    {
                        "interface": service_name,
                        "implementation": "factory",
                        "scope": "transient",
                        "name": service_name,
                        "is_instance": False,
                        "has_factory": True,
                    }
                )

        return registrations

    def create_scope(self):
        """创建依赖作用域（简化实现）"""
        # 返回当前容器的副本作为作用域
        return self

    def validate_dependencies(self) -> list[str]:
        """验证依赖关系"""
        # ServiceContainer的简化实现，返回空错误列表
        # 实际的依赖验证逻辑可以根据需要添加
        return []

    def clear(self) -> None:
        """清空所有服务"""
        self._services.clear()
        self._factories.clear()
        self._singletons.clear()
        self.logger.info("清空所有服务")


# 全局服务容器实例
_container = ServiceContainer()


def get_container() -> ServiceContainer:
    """获取全局服务容器"""
    return _container


def register_data_catalog_services():
    """注册数据目录相关服务"""
    from core.data.catalog_service_adapter import CatalogServiceAdapter
    from core.data.unified_data_access_service import UnifiedDataAccessService
    from core.events.data_update_notifier import DataUpdateNotifier

    container = get_container()

    # 注册统一数据访问服务
    container.register_singleton(
        UnifiedDataAccessService, UnifiedDataAccessService, "UnifiedDataAccessService"
    )

    # 注册数据更新通知器
    container.register_singleton(DataUpdateNotifier, DataUpdateNotifier, "DataUpdateNotifier")

    # 注册数据目录服务适配器
    def catalog_adapter_factory():
        unified_service = container.get(UnifiedDataAccessService, "UnifiedDataAccessService")
        return CatalogServiceAdapter(unified_service)

    container._factories["IDataCatalogService"] = catalog_adapter_factory

    logging.getLogger(__name__).info("数据目录服务注册完成")


def reset_container():
    """重置全局服务容器"""
    global _container
    _container = ServiceContainer()

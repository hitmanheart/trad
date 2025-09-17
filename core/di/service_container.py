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
        service_name = name or interface.__name__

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
        service_name = name or interface.__name__

        def factory():
            instance = implementation()
            self.logger.debug(f"创建瞬态服务: {service_name}")
            return instance

        self._factories[service_name] = factory
        self.logger.info(f"注册瞬态服务: {service_name} -> {implementation.__name__}")

    def register_instance(self, interface: type[T], instance: T, name: str = None) -> None:
        """注册服务实例

        Args:
            interface: 服务接口类型
            instance: 服务实例
            name: 服务名称（可选）
        """
        service_name = name or interface.__name__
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

    container = get_container()

    # 注册统一数据访问服务
    container.register_singleton(
        UnifiedDataAccessService, UnifiedDataAccessService, "UnifiedDataAccessService"
    )

    # 注册数据目录服务适配器
    def catalog_adapter_factory():
        unified_service = container.get(UnifiedDataAccessService, "UnifiedDataAccessService")
        return CatalogServiceAdapter(unified_service)

    container._factories["IDataCatalogService"] = catalog_adapter_factory

    logging.getLogger(__name__).info("数据目录服务注册完成")

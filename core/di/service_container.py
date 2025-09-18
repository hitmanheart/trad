"""服务依赖注入容器

提供统一的服务依赖管理和注入能力，支持渐进式迁移。
"""

import inspect
import logging
from typing import Any, TypeVar, Union

from core.audit import AuditLogger
from core.di.exceptions import (
    CircularDependencyError,
    DependencyResolutionError,
    ServiceNotFoundException,
)

T = TypeVar("T")


class ServiceContainer:
    """服务容器实现

    提供依赖注入功能，支持：
    - 服务注册（单例、瞬态）
    - 构造函数参数自动注入
    - 循环依赖检测
    - 依赖验证
    """

    def __init__(self):
        self._services: dict[str, Any] = {}  # 单例服务实例
        self._factories: dict[str, callable] = {}  # 工厂函数
        self._registrations: dict[str, dict[str, Any]] = {}  # 注册信息
        self._resolution_stack: list[str] = []  # 解析栈，用于循环依赖检测
        self._singletons: dict[str, Any] = {}
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()
        self.logger.info("ServiceContainer初始化完成")

    def register_singleton(
        self, interface: type[T], implementation: type[T], name: str = None
    ) -> "ServiceContainer":
        """注册单例服务

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称（可选）

        Returns:
            容器实例（支持链式调用）
        """
        service_name = name or (
            interface.__name__ if hasattr(interface, "__name__") else str(interface)
        )

        # 记录注册信息
        self._registrations[service_name] = {
            "interface": interface,
            "implementation": implementation,
            "scope": "singleton",
            "name": service_name,
        }

        def factory():
            if service_name not in self._singletons:
                # 检查是否为工厂函数（callable但不是类）
                if callable(implementation) and not inspect.isclass(implementation):
                    # 尝试传递容器参数给工厂函数
                    try:
                        instance = implementation(self)
                    except TypeError:
                        # 如果工厂函数不接受容器参数，直接调用
                        instance = implementation()
                else:
                    # 使用依赖注入创建实例
                    instance = self._create_instance_with_injection(implementation)

                self._singletons[service_name] = instance
                self.logger.debug(f"创建单例服务: {service_name}")
            return self._singletons[service_name]

        self._factories[service_name] = factory
        self.logger.info(f"注册单例服务: {service_name} -> {implementation.__name__}")
        return self

    def register_transient(
        self, interface: type[T], implementation: type[T], name: str = None
    ) -> "ServiceContainer":
        """注册瞬态服务

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称（可选）

        Returns:
            容器实例（支持链式调用）
        """
        service_name = name or (
            interface.__name__ if hasattr(interface, "__name__") else str(interface)
        )

        # 记录注册信息
        self._registrations[service_name] = {
            "interface": interface,
            "implementation": implementation,
            "scope": "transient",
            "name": service_name,
        }

        def factory():
            # 检查是否为工厂函数（callable但不是类）
            if callable(implementation) and not inspect.isclass(implementation):
                # 尝试传递容器参数给工厂函数
                try:
                    instance = implementation(self)
                except TypeError:
                    # 如果工厂函数不接受容器参数，直接调用
                    instance = implementation()
            else:
                # 使用依赖注入创建实例
                instance = self._create_instance_with_injection(implementation)
            self.logger.debug(f"创建瞬态服务: {service_name}")
            return instance

        self._factories[service_name] = factory
        impl_name = (
            implementation.__name__ if hasattr(implementation, "__name__") else str(implementation)
        )
        self.logger.info(f"注册瞬态服务: {service_name} -> {impl_name}")
        return self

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

    def get(self, interface: type[T], name: str = None) -> T:
        """获取服务实例

        Args:
            interface: 服务接口类型
            name: 服务名称（可选）

        Returns:
            服务实例

        Raises:
            ValueError: 当服务未注册时
        """
        # 处理字符串类型的服务名称
        if isinstance(interface, str):
            service_name = name or interface
        else:
            service_name = name or interface.__name__

        # 优先返回已注册的实例
        if service_name in self._services:
            return self._services[service_name]

        # 使用工厂方法创建实例
        if service_name in self._factories:
            return self._factories[service_name]()

        # 服务未找到，抛出异常
        self.logger.warning(f"未找到服务: {service_name}")
        raise ValueError(f"Service not registered: {service_name}")

    def has(self, interface, name: str = None) -> bool:
        """检查是否存在服务

        Args:
            interface: 服务接口类型或字符串名称
            name: 服务名称（可选）

        Returns:
            是否存在服务
        """
        if isinstance(interface, str):
            service_name = interface
        else:
            service_name = name or interface.__name__
        return service_name in self._services or service_name in self._factories

    def register_factory(
        self, interface: type[T], factory: callable, name: str = None
    ) -> "ServiceContainer":
        """注册工厂函数

        Args:
            interface: 服务接口类型或服务名称字符串
            factory: 工厂函数
            name: 服务名称（可选）

        Returns:
            容器实例（支持链式调用）
        """
        # 处理字符串类型的interface
        if isinstance(interface, str):
            service_name = name or interface
        else:
            service_name = name or interface.__name__

        def wrapper():
            try:
                # 尝试传递容器参数
                return factory(self)
            except TypeError:
                # 如果不需要参数，直接调用
                return factory()

        self._factories[service_name] = wrapper

        # 记录注册信息
        self._registrations[service_name] = {
            "interface": interface,
            "implementation": factory,
            "scope": "factory",
            "name": service_name,
        }

        self.logger.info(f"注册工厂函数: {service_name}")
        return self

    def register(
        self, interface: type[T], implementation: type[T], scope=None, name: str = None
    ) -> "ServiceContainer":
        """注册服务（兼容Container接口）

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            scope: 生命周期作用域（可选，默认单例）
            name: 服务名称（可选）

        Returns:
            容器实例（支持链式调用）
        """
        # 导入LifecycleScope以支持作用域参数
        from core.interfaces.i_dependency_container import LifecycleScope

        if scope == LifecycleScope.TRANSIENT:
            self.register_transient(interface, implementation, name)
        else:
            # 默认为单例
            self.register_singleton(interface, implementation, name)
        return self

    def resolve(self, interface: type[T], name: str = None) -> T:
        """解析服务实例，支持构造函数参数自动注入

        Args:
            interface: 服务接口类型
            name: 服务名称（可选）

        Returns:
            服务实例

        Raises:
            CircularDependencyError: 检测到循环依赖
            DependencyResolutionError: 依赖解析失败
            ServiceNotFoundException: 服务未注册
        """
        service_name = name or interface.__name__

        # 检查循环依赖
        if service_name in self._resolution_stack:
            cycle = " -> ".join(self._resolution_stack + [service_name])
            raise CircularDependencyError(f"检测到循环依赖: {cycle}")

        # 尝试从现有实例或工厂获取
        try:
            instance = self.get(interface, name)
            return instance
        except ValueError:
            # 服务未注册，继续尝试依赖注入
            pass

        # 检查是否有注册信息
        if service_name not in self._registrations:
            raise ServiceNotFoundException(f"服务未注册: {service_name}")

        registration = self._registrations[service_name]
        implementation = registration.get("implementation")

        if not implementation:
            raise DependencyResolutionError(f"服务实现未找到: {service_name}")

        # 添加到解析栈
        self._resolution_stack.append(service_name)

        try:
            # 创建实例，支持构造函数参数自动注入
            instance = self._create_instance_with_injection(implementation)

            # 如果是单例，缓存实例
            if registration.get("scope") != "transient":
                self._services[service_name] = instance

            self.logger.info(f"成功解析服务: {service_name}")
            return instance

        finally:
            # 从解析栈中移除
            self._resolution_stack.pop()

    def _create_instance_with_injection(self, implementation: type) -> Any:
        """创建实例，支持构造函数参数自动注入"""
        if not inspect.isclass(implementation):
            return implementation()

        # 获取构造函数签名
        sig = inspect.signature(implementation.__init__)
        kwargs = {}

        for param_name, param in sig.parameters.items():
            if param_name == "self":
                continue

            # 检查是否有类型注解
            if param.annotation != inspect.Parameter.empty:
                try:
                    # 递归解析依赖
                    dependency = self.resolve(param.annotation)
                    kwargs[param_name] = dependency
                except (
                    CircularDependencyError,
                    DependencyResolutionError,
                    ServiceNotFoundException,
                ):
                    # 检查是否为可选参数
                    if param.default != inspect.Parameter.empty:
                        kwargs[param_name] = param.default
                    elif self._is_optional_type(param.annotation):
                        kwargs[param_name] = None
                    else:
                        # 必需依赖无法解析，重新抛出异常
                        raise

        return implementation(**kwargs)

    def _is_optional_type(self, annotation: Any) -> bool:
        """检查类型是否为Optional类型"""
        # 处理Union类型（Optional[T] 等价于 Union[T, None]）
        if hasattr(annotation, "__origin__") and annotation.__origin__ is Union:
            return type(None) in annotation.__args__

        # 处理字符串形式的类型注解
        if isinstance(annotation, str):
            return annotation.startswith("Optional[") or "None" in annotation

        return False

    def is_registered(self, interface: type | str, name: str = None) -> bool:
        """检查服务是否已注册

        Args:
            interface: 接口类型或名称
            name: 可选的服务名称

        Returns:
            bool: 是否已注册
        """
        service_name = interface.__name__ if hasattr(interface, "__name__") else str(interface)

        # 如果指定了名称，使用名称作为键
        if name:
            service_key = name
        else:
            service_key = service_name

        # 检查是否在注册信息中
        if service_key in self._registrations:
            return True

        # 检查是否在单例服务中
        if service_key in self._services:
            return True

        # 检查是否在工厂函数中
        if service_key in self._factories:
            return True

        return False

    def try_resolve(self, interface: type, name: str = None) -> any:
        """尝试解析服务，如果失败返回None"""
        try:
            return self.get(interface, name)
        except RuntimeError:
            return None

    def get_registrations(self, interface: type = None) -> list[dict[str, Any]]:
        """获取注册信息

        Args:
            interface: 可选的接口类型，用于过滤

        Returns:
            List[Dict[str, Any]]: 注册信息列表
        """
        if interface is None:
            # 返回所有注册信息
            return [
                {
                    "interface": (
                        reg.get("interface", {}).get("__name__", "Unknown")
                        if isinstance(reg.get("interface"), type)
                        else str(reg.get("interface", "Unknown"))
                    ),
                    "implementation": (
                        reg.get("implementation", {}).get("__name__", "Unknown")
                        if isinstance(reg.get("implementation"), type)
                        else str(reg.get("implementation", "Unknown"))
                    ),
                    "scope": reg.get("scope", "unknown"),
                    "name": reg.get("name", "unknown"),
                }
                for reg in self._registrations.values()
            ]
        else:
            # 过滤特定接口的注册信息
            interface_name = (
                interface.__name__ if hasattr(interface, "__name__") else str(interface)
            )
            filtered_registrations = []

            for reg in self._registrations.values():
                reg_interface = reg.get("interface")
                if reg_interface == interface or (
                    hasattr(reg_interface, "__name__") and reg_interface.__name__ == interface_name
                ):
                    implementation = reg.get("implementation")
                    impl_name = (
                        implementation.__name__
                        if isinstance(implementation, type)
                        else str(implementation)
                    )

                    filtered_registrations.append(
                        {
                            "interface": interface_name,
                            "implementation": impl_name,
                            "scope": reg.get("scope", "unknown"),
                            "name": reg.get("name", "unknown"),
                        }
                    )

            return filtered_registrations

    def create_scope(self):
        """创建依赖作用域（简化实现）"""
        # 返回当前容器的副本作为作用域
        return self

    def __enter__(self):
        """支持上下文管理器协议"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """支持上下文管理器协议"""
        pass

    def validate_dependencies(self) -> list[str]:
        """验证所有注册服务的依赖关系

        Returns:
            list[str]: 依赖验证错误列表，空列表表示无错误
        """
        errors = []

        for service_name, registration in self._registrations.items():
            implementation = registration.get("implementation")
            if not implementation or not inspect.isclass(implementation):
                continue

            try:
                # 获取构造函数签名
                sig = inspect.signature(implementation.__init__)

                for param_name, param in sig.parameters.items():
                    if param_name == "self":
                        continue

                    # 检查是否有类型注解
                    if param.annotation != inspect.Parameter.empty:
                        dependency_name = (
                            param.annotation.__name__
                            if hasattr(param.annotation, "__name__")
                            else str(param.annotation)
                        )

                        # 检查依赖是否已注册
                        is_registered = (
                            dependency_name in self._registrations
                            or dependency_name in self._services
                        )

                        if not is_registered:
                            # 检查是否为可选参数
                            is_optional = (
                                param.default != inspect.Parameter.empty
                                or self._is_optional_type(param.annotation)
                            )

                            if not is_optional:
                                errors.append(
                                    f"服务 {service_name} 的依赖 {dependency_name} 未注册"
                                )

            except Exception as e:
                errors.append(f"验证服务 {service_name} 时出错: {str(e)}")

        return errors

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
    from core.data.unified_catalog_adapter import create_unified_catalog_adapter
    from core.data.unified_data_access_service import UnifiedDataAccessService
    from core.events.data_update_notifier import DataUpdateNotifier

    container = get_container()

    # 注册数据更新通知器
    container.register_singleton(DataUpdateNotifier, DataUpdateNotifier, "DataUpdateNotifier")

    # 注册统一数据访问服务（工厂函数避免循环依赖）
    def create_unified_data_access_service():
        return UnifiedDataAccessService()

    container.register_factory("UnifiedDataAccessService", create_unified_data_access_service)

    # 注册IDataCatalogService及其别名CatalogService
    def get_catalog_service():
        unified_service = container.get("UnifiedDataAccessService")
        return create_unified_catalog_adapter(unified_service)

    container.register_factory("IDataCatalogService", get_catalog_service)
    container.register_factory("CatalogService", get_catalog_service)

    logging.getLogger(__name__).info("统一数据目录服务注册完成")


def reset_container():
    """重置全局服务容器"""
    global _container
    _container = ServiceContainer()

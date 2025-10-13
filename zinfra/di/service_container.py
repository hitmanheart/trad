"""服务容器实现"""

import inspect
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from zinfra.base.audit import AuditLogger

T = TypeVar("T")


class ServiceContainer:
    """服务容器实现
    
    该类负责管理应用程序中的服务注册和解析。
    支持单例、瞬态和工厂模式的服务注册。
    """

    def __init__(self):
        self._services: dict[str, Any] = {}  # 服务实例
        self._factories: dict[str, Callable] = {}  # 工厂函数
        self._registrations: dict[str, dict[str, Any]] = {}  # 注册信息
        # 解析栈，用于循环依赖检查
        self._resolution_stack: list[str] = []
        self._singletons: dict[str, Any] = {}
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()
        self.logger.info("ServiceContainer初始化完成")

    def register_singleton(
        self, interface: type[T], implementation: type[T], name: str | None = None,
    ) -> "ServiceContainer":
        """注册单例服务

        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称，可选
        Returns:
            容器实例，支持链式调用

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
                # 检查是否为工厂函数，callable但不是类
                if callable(implementation) and not inspect.isclass(implementation):
                    # 尝试传入容器参数调用工厂函数
                    try:
                        instance = implementation(self)
                    except TypeError:
                        # 如果工厂函数不接受容器参数，则直接调用
                        instance = implementation()
                else:
                    # 使用依赖注入构建实例
                    instance = self._create_instance_with_injection(implementation)

                self._singletons[service_name] = instance
                self.logger.debug(f"创建服务实例: {service_name}")
            return self._singletons[service_name]

        self._factories[service_name] = factory
        self.logger.info(f"注册单例服务: {service_name} -> {implementation.__name__}")
        return self

    def register_transient(
        self, interface: type[T], implementation: type[T], name: str | None = None,
    ) -> "ServiceContainer":
        """注册瞬态服务
        
        Args:
            interface: 服务接口类型
            implementation: 服务实现类型
            name: 服务名称，可选
        Returns:
            容器实例，支持链式调用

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
            # 检查是否为工厂函数，callable但不是类
            if callable(implementation) and not inspect.isclass(implementation):
                # 尝试传入容器参数调用工厂函数
                try:
                    instance = implementation(self)
                except TypeError:
                    # 如果工厂函数不接受容器参数，则直接调用
                    instance = implementation()
            else:
                # 使用依赖注入构建实例
                instance = self._create_instance_with_injection(implementation)
            self.logger.debug(f"创建瞬态服务 {service_name}")
            return instance

        self._factories[service_name] = factory
        impl_name = (
            implementation.__name__ if hasattr(implementation, "__name__") else str(implementation)
        )
        self.logger.info(f"注册瞬态服务 {service_name} -> {impl_name}")
        return self

    def register_instance(self, interface: type[T], instance: T, name: str | None = None) -> None:
        """注册服务实例

        Args:
            interface: 服务接口类型
            instance: 服务实例
            name: 服务名称，可选

        """
        service_name = name or (
            interface.__name__ if hasattr(interface, "__name__") else str(interface)
        )
        self._services[service_name] = instance
        self.logger.info(f"注册服务实例: {service_name}")

    def get(self, interface: type[T], name: str | None = None) -> T:
        """获取服务实例

        Args:
            interface: 服务接口类型或字符串名称
            name: 服务名称，可选
        Returns:
            服务实例

        Raises:
            ValueError: 当服务未注册时

        """
        # 处理字符串类型的service名称
        if isinstance(interface, str):
            service_name = name or interface
        else:
            service_name = name or interface.__name__

        # 传递已注册的实例
        if service_name in self._services:
            return self._services[service_name]

        # 使用工厂方法构建实例
        if service_name in self._factories:
            return self._factories[service_name]()

        # 服务未找到，应抛出异常
        self.logger.warning(f"服务未找到 {service_name}")
        raise ValueError(f"Service not registered: {service_name}")

    def has(self, interface, name: str | None = None) -> bool:
        """检查是否存在服务
        
        Args:
            interface: 服务接口类型或字符串名称
            name: 服务名称，可选
        Returns:
            是否存在服务

        """
        if isinstance(interface, str):
            service_name = interface
        else:
            service_name = name or interface.__name__
        return service_name in self._services or service_name in self._factories

    def register_factory(
        self, interface: type[T], factory: Callable, name: str | None = None,
    ) -> "ServiceContainer":
        """注册工厂函数

        Args:
            interface: 服务接口类型或服务名称字符串
            factory: 工厂函数
            name: 服务名称，可选
        Returns:
            容器实例，支持链式调用

        """
        # 处理字符串类型的interface
        if isinstance(interface, str):
            service_name = name or interface
        else:
            service_name = name or interface.__name__

        def wrapper():
            try:
                # 尝试传入容器参数调用
                return factory(self)
            except TypeError:
                # 如果无参数，则直接调用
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

    def _create_instance_with_injection(self, cls):
        """使用依赖注入创建实例

        Args:
            cls: 要实例化的类

        Returns:
            类的实例

        """
        # 获取类的构造函数签名
        sig = inspect.signature(cls.__init__)
        kwargs = {}

        # 遍历构造函数参数
        for param_name, param in sig.parameters.items():
            # 跳过self参数
            if param_name == "self":
                continue

            # 检查是否有类型注解
            if param.annotation != inspect.Parameter.empty:
                # 解析依赖
                dependency = self.get(param.annotation)
                kwargs[param_name] = dependency

        # 创建实例
        return cls(**kwargs)

    def get_registrations(self) -> dict[str, dict[str, Any]]:
        """获取所有注册信息
        
        Returns:
            注册信息字典

        """
        return self._registrations.copy()

    def clear(self) -> None:
        """清除所有注册信息"""
        self._services.clear()
        self._factories.clear()
        self._registrations.clear()
        self._singletons.clear()
        self._resolution_stack.clear()
        self.logger.info("服务容器已清空")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.clear()


# 全局容器实例
_global_service_container = None


def get_container() -> ServiceContainer:
    """获取全局服务容器实例"""
    global _global_service_container
    if _global_service_container is None:
        _global_service_container = ServiceContainer()
    return _global_service_container

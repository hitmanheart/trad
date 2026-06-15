"""审计服务容器实现

专门用于需要审计日志的服务注册和解析场景。
"""

import inspect
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from zinfra.base.audit import AuditLogger

T = TypeVar("T")
AUDIT_CONTAINER_INSTANCE_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)


class AuditServiceContainer:
    """审计服务容器实现

    专门用于需要审计日志的服务注册和解析场景。
    支持单例、瞬态和工厂模式的服务注册，并记录审计日志。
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
        self.logger.info("AuditServiceContainer初始化完成")

    def register(
        self, interface: type[T], implementation: type[T] | None = None, name: str | None = None, scope: str = "singleton"
    ) -> "AuditServiceContainer":
        """兼容注册入口，默认按单例注册；scope=transient 时走瞬态。"""
        if scope == "transient":
            return self.register_transient(interface, implementation or interface, name=name)
        return self.register_singleton(interface, implementation or interface, name=name)

    def register_singleton(
        self,
        interface: type[T],
        implementation: type[T],
        name: str | None = None,
    ) -> "AuditServiceContainer":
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
            "lifecycle": "singleton",
            "name": service_name,
        }

        # 审计日志
        self.audit_logger.info(
            stage="service_registration",
            event="singleton_registered",
            data={
                "service_name": service_name,
                "interface": (
                    interface.__name__ if hasattr(interface, "__name__") else str(interface)
                ),
                "implementation": (
                    implementation.__name__
                    if hasattr(implementation, "__name__")
                    else str(implementation)
                ),
                "lifecycle": "singleton",
            },
        )

        self._factories[service_name] = lambda: self._create_instance(implementation)
        self.logger.debug("注册单例服务: %s", service_name)
        return self

    def register_transient(
        self,
        interface: type[T],
        implementation: type[T],
        name: str | None = None,
    ) -> "AuditServiceContainer":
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
            # 检查是否为工厂函数：callable但不是类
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
            self.logger.debug("创建瞬态服务 %s", service_name)
            return instance

        self._factories[service_name] = factory
        impl_name = (
            implementation.__name__ if hasattr(implementation, "__name__") else str(implementation)
        )
        self.logger.info("注册瞬态服务 %s -> %s", service_name, impl_name)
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

        # 记录注册信息
        self._services[service_name] = instance
        self.logger.info("注册服务实例: %s", service_name)

    def get(self, interface: type[T], name: str | None = None) -> T:
        """获取服务实例

        Args:
            interface: 服务接口类型或字符串名称
            name: 服务名称，可选
        Returns:
            服务实例

        Raises:
            ValueError: 当服务未注册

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
        self.logger.warning("服务未找到 %s", service_name)
        raise ValueError(f"Service not registered: {service_name}")

    def has(self, interface: type[T] | str, name: str | None = None) -> bool:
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
        self,
        interface: type[T],
        factory: Callable,
        name: str | None = None,
    ) -> "AuditServiceContainer":
        """注册工厂服务

        Args:
            interface: 服务接口类型
            factory: 工厂函数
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
            "factory": factory,
            "lifecycle": "factory",
            "name": service_name,
        }

        # 审计日志
        self.audit_logger.info(
            stage="service_registration",
            event="factory_registered",
            data={
                "service_name": service_name,
                "interface": (
                    interface.__name__ if hasattr(interface, "__name__") else str(interface)
                ),
                "lifecycle": "factory",
            },
        )

        self._factories[service_name] = factory
        self.logger.debug("注册工厂服务: %s", service_name)
        return self

    def _create_instance(self, implementation: type[T]) -> T:
        """创建实例

        Args:
            implementation: 实现类
        Returns:
            实例

        """
        try:
            instance = implementation()
            self.logger.debug("创建实例: %s", implementation.__name__)
            return instance
        except AUDIT_CONTAINER_INSTANCE_EXCEPTIONS as e:
            self.logger.error("创建实例失败: %s, 错误: %s", implementation.__name__, e)
            raise

    def _create_instance_with_injection(self, implementation: type[T]) -> T:
        """使用依赖注入创建实例

        Args:
            implementation: 实现类
        Returns:
            实例

        """
        try:
            # 获取构造函数参数
            signature = inspect.signature(implementation.__init__)
            parameters = signature.parameters

            # 构建参数
            args = {}
            for param_name, param in parameters.items():
                if param_name == "self":
                    continue

                # 尝试从容器解析依赖
                if hasattr(param.annotation, "__name__"):
                    try:
                        args[param_name] = self.get(param.annotation)
                    except ValueError:
                        # 如果无法解析，使用默认值
                        if param.default != inspect.Parameter.empty:
                            args[param_name] = param.default
                        else:
                            raise

            instance = implementation(**args)
            self.logger.debug("使用依赖注入创建实例: %s", implementation.__name__)
            return instance
        except AUDIT_CONTAINER_INSTANCE_EXCEPTIONS as e:
            self.logger.error("使用依赖注入创建实例失败: %s, 错误: %s", implementation.__name__, e)
            raise

    def dispose(self) -> None:
        """释放容器资源

        清理所有单例实例和注册信息。
        """
        self._services.clear()
        self._factories.clear()
        self._registrations.clear()
        self._singletons.clear()
        self._resolution_stack.clear()
        self.logger.info("AuditServiceContainer资源已释放")

    def get_registrations(self) -> dict[str, dict[str, Any]]:
        """获取所有注册信息

        Returns:
            注册信息字典

        """
        return self._registrations.copy()

    def get_services(self) -> dict[str, Any]:
        """获取所有服务实例

        Returns:
            服务实例字典

        """
        return self._services.copy()

    def get_factories(self) -> dict[str, Callable]:
        """获取所有工厂函数

        Returns:
            工厂函数字典

        """
        return self._factories.copy()

"""依赖注入容器实现

提供轻量级的依赖注入容器，支持组件注册、解析和生命周期管理。
"""

import inspect
import logging
import threading
from collections.abc import Callable
from typing import Any, TypeVar, Union

from core.exceptions import ServiceNotFoundException
from core.interfaces.i_dependency_container import (
    CircularDependencyError,
    DependencyResolutionError,
    IDependencyContainer,
    IDependencyScope,
    LifecycleScope,
)

# Backward compatibility alias
LifecycleType = LifecycleScope

T = TypeVar("T")

# 创建logger实例
logger = logging.getLogger(__name__)


class ComponentRegistration:
    """组件注册信息"""

    def __init__(
        self,
        interface: type,
        implementation: type | Callable,
        scope: LifecycleScope,
        name: str | None = None,
        factory: Callable | None = None,
        instance: Any = None,
    ):
        self.interface = interface
        self.implementation = implementation
        self.scope = scope
        self.name = name
        self.factory = factory
        self.instance = instance
        self.is_instance = instance is not None


class Container(IDependencyContainer):
    """依赖注入容器实现"""

    def __init__(self):
        self._registrations: dict[str, ComponentRegistration] = {}
        self._singletons: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._resolution_stack: list[str] = []
        self._services: dict[str, ComponentRegistration] = {}
        self._instances: dict[str, Any] = {}

    def _get_key(self, interface: type, name: str | None = None) -> str:
        """生成注册键"""
        if isinstance(interface, str):
            base_key = interface
        else:
            # 处理UnionType等没有__name__属性的类型
            if hasattr(interface, "__name__"):
                base_key = f"{interface.__module__}.{interface.__name__}"
            else:
                base_key = str(interface)
        return f"{base_key}#{name}" if name else base_key

    def register(
        self,
        interface: type[T],
        implementation: type[T] | Callable[[], T],
        scope: Union[LifecycleScope, "LifecycleType"] = LifecycleScope.SINGLETON,
        name: str | None = None,
    ) -> "Container":
        """注册组件"""
        key = self._get_key(interface, name)

        with self._lock:
            registration = ComponentRegistration(
                interface=interface, implementation=implementation, scope=scope, name=name
            )
            self._registrations[key] = registration

        return self

    def register_instance(
        self, interface: type[T], instance: T, name: str | None = None
    ) -> "Container":
        """注册实例"""
        key = self._get_key(interface, name)

        with self._lock:
            registration = ComponentRegistration(
                interface=interface,
                implementation=type(instance),
                scope=LifecycleScope.SINGLETON,
                name=name,
                instance=instance,
            )
            self._registrations[key] = registration
            self._singletons[key] = instance

        return self

    def register_factory(
        self,
        interface: type[T],
        factory: Callable[["Container"], T],
        scope: Union[LifecycleScope, "LifecycleType"] = LifecycleScope.SINGLETON,
        name: str | None = None,
    ) -> "Container":
        """注册工厂函数"""
        key = self._get_key(interface, name)

        with self._lock:
            registration = ComponentRegistration(
                interface=interface, implementation=None, scope=scope, name=name, factory=factory
            )
            self._registrations[key] = registration

        return self

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析组件"""
        # 处理字符串前向引用
        resolved_interface = interface
        if isinstance(interface, str):
            # 尝试在调用栈中找到合适的模块来解析字符串引用
            import sys

            frame = sys._getframe(1)
            while frame:
                if "self" in frame.f_locals and hasattr(frame.f_locals["self"], "__class__"):
                    module = inspect.getmodule(frame.f_locals["self"].__class__)
                    if module and hasattr(module, interface):
                        resolved_interface = getattr(module, interface)
                        break
                frame = frame.f_back

                # 如果还没找到，尝试在所有已加载的模块中查找
                if resolved_interface == interface:
                    for _, module_obj in sys.modules.items():
                        if module_obj and hasattr(module_obj, interface):
                            resolved_interface = getattr(module_obj, interface)
                            break

        key = self._get_key(resolved_interface, name)

        # 检查循环依赖
        if key in self._resolution_stack:
            cycle = " -> ".join(self._resolution_stack + [key])
            raise CircularDependencyError(f"检测到循环依赖: {cycle}")

        with self._lock:
            if key not in self._registrations:
                # 处理不同类型的interface
                if isinstance(interface, str):
                    interface_name = interface
                elif hasattr(resolved_interface, '__name__'):
                    interface_name = resolved_interface.__name__
                else:
                    interface_name = str(resolved_interface)
                raise ServiceNotFoundException(f"Service not registered: {interface_name}")

            registration = self._registrations[key]

            # 如果是已注册的实例，直接返回
            if registration.is_instance:
                return registration.instance

            # 单例模式检查
            if registration.scope == LifecycleScope.SINGLETON and key in self._singletons:
                return self._singletons[key]

            # 创建实例
            self._resolution_stack.append(key)
            try:
                instance = self._create_instance(registration)

                # 单例缓存
                if registration.scope == LifecycleScope.SINGLETON:
                    self._singletons[key] = instance

                return instance
            finally:
                self._resolution_stack.pop()

    def try_resolve(self, interface: type[T], name: str | None = None) -> T | None:
        """尝试解析组件"""
        try:
            return self.resolve(interface, name)
        except DependencyResolutionError:
            return None

    def is_registered(self, interface: type, name: str | None = None) -> bool:
        """检查组件是否已注册"""
        key = self._get_key(interface, name)
        return key in self._registrations

    def get_registrations(self, interface: type | None = None) -> list[dict[str, Any]]:
        """获取注册信息"""
        registrations = []

        for key, reg in self._registrations.items():
            if interface is None or reg.interface == interface:
                # 处理interface和implementation可能是UnionType的情况
                interface_name = (
                    reg.interface.__name__
                    if hasattr(reg.interface, "__name__")
                    else str(reg.interface)
                )
                implementation_name = (
                    reg.implementation.__name__
                    if reg.implementation and hasattr(reg.implementation, "__name__")
                    else "Factory"
                    if not reg.implementation
                    else str(reg.implementation)
                )
                registrations.append(
                    {
                        "interface": interface_name,
                        "implementation": implementation_name,
                        "scope": reg.scope.value,
                        "name": reg.name,
                        "is_instance": reg.is_instance,
                    }
                )

        return registrations

    def create_scope(self) -> "DependencyScope":
        """创建依赖作用域"""
        return DependencyScope(self)

    def validate_dependencies(self) -> list[str]:
        """验证依赖关系"""
        errors = []

        for key, registration in self._registrations.items():
            if registration.is_instance or registration.factory:
                continue

            try:
                # 尝试获取构造函数参数
                if inspect.isclass(registration.implementation):
                    sig = inspect.signature(registration.implementation.__init__)
                    for param_name, param in sig.parameters.items():
                        if param_name == "self":
                            continue

                        if param.annotation != inspect.Parameter.empty:
                            # 处理字符串前向引用
                            annotation = param.annotation
                            if isinstance(annotation, str):
                                # 尝试解析字符串前向引用
                                module = inspect.getmodule(registration.implementation)
                                if module and hasattr(module, annotation):
                                    annotation = getattr(module, annotation)
                                else:
                                    # 如果无法解析，使用字符串作为键
                                    param_key = annotation
                                    if (
                                        param_key not in self._registrations
                                        and param.default == inspect.Parameter.empty
                                    ):
                                        # 处理interface可能是UnionType的情况
                                        interface_name = (
                                            registration.interface.__name__
                                            if hasattr(registration.interface, "__name__")
                                            else str(registration.interface)
                                        )
                                        errors.append(
                                            f"组件 {interface_name} 的依赖 {annotation} 未注册"
                                        )
                                    continue

                            param_key = self._get_key(annotation)
                            if (
                                param_key not in self._registrations
                                and param.default == inspect.Parameter.empty
                            ):
                                # 处理不同类型的annotation
                                if isinstance(param.annotation, str):
                                    param_name = annotation
                                elif hasattr(annotation, "__name__"):
                                    param_name = annotation.__name__
                                else:
                                    # 处理UnionType等没有__name__属性的类型
                                    param_name = str(annotation)
                                # 处理interface可能是UnionType的情况
                                interface_name = (
                                    registration.interface.__name__
                                    if hasattr(registration.interface, "__name__")
                                    else str(registration.interface)
                                )
                                errors.append(f"组件 {interface_name} 的依赖 {param_name} 未注册")
            except Exception as e:
                # 处理interface可能是UnionType的情况
                interface_name = (
                    registration.interface.__name__
                    if hasattr(registration.interface, "__name__")
                    else str(registration.interface)
                )
                errors.append(f"验证组件 {interface_name} 时出错: {str(e)}")

        return errors

    def clear(self) -> None:
        """清除所有注册"""
        with self._lock:
            self._registrations.clear()
            self._singletons.clear()
            self._resolution_stack.clear()

    def _create_instance(self, registration: ComponentRegistration) -> Any:
        """创建组件实例"""
        if registration.factory:
            return registration.factory(self)

        if not inspect.isclass(registration.implementation):
            # 如果是函数，直接调用
            return registration.implementation()

        # 获取构造函数参数
        sig = inspect.signature(registration.implementation.__init__)
        kwargs = {}

        for param_name, param in sig.parameters.items():
            if param_name == "self":
                continue

            if param.annotation != inspect.Parameter.empty:
                # 处理字符串前向引用
                annotation = param.annotation
                if isinstance(annotation, str):
                    # 尝试在当前模块的全局命名空间中查找类
                    module = inspect.getmodule(registration.implementation)
                    if module and hasattr(module, annotation):
                        annotation = getattr(module, annotation)
                    else:
                        # 如果在当前模块找不到，尝试在全局命名空间中查找
                        import sys

                        for module_name, module_obj in sys.modules.items():
                            if module_obj and hasattr(module_obj, annotation):
                                annotation = getattr(module_obj, annotation)
                                break

                # 尝试解析依赖
                try:
                    dependency = self.resolve(annotation)
                    kwargs[param_name] = dependency
                except CircularDependencyError:
                    # 循环依赖错误应该直接向上传播
                    raise
                except DependencyResolutionError:
                    if param.default == inspect.Parameter.empty:
                        # 处理不同类型的annotation
                        if isinstance(param.annotation, str):
                            param_name = param.annotation
                        elif hasattr(param.annotation, "__name__"):
                            param_name = param.annotation.__name__
                        else:
                            param_name = str(param.annotation)

                        # 处理interface可能是UnionType的情况
                        interface_name = (
                            registration.interface.__name__
                            if hasattr(registration.interface, "__name__")
                            else str(registration.interface)
                        )
                        raise DependencyResolutionError(
                            f"无法解析组件 {interface_name} 的依赖 {param_name}"
                        )

        return registration.implementation(**kwargs)


class DependencyScope(IDependencyScope):
    """依赖作用域实现"""

    def __init__(self, container: Container):
        self._container = container
        self._scoped_instances: dict[str, Any] = {}
        self._disposed = False

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """在作用域内解析组件"""
        if self._disposed:
            raise DependencyResolutionError("作用域已释放")

        key = self._container._get_key(interface, name)

        # 检查作用域缓存
        if key in self._scoped_instances:
            return self._scoped_instances[key]

        # 从容器解析
        instance = self._container.resolve(interface, name)

        # 缓存到作用域
        registration = self._container._registrations.get(key)
        if registration and registration.scope == LifecycleScope.SCOPED:
            self._scoped_instances[key] = instance

        return instance

    def dispose(self) -> None:
        """释放作用域资源"""
        if not self._disposed:
            # 释放实现了dispose方法的实例
            for instance in self._scoped_instances.values():
                if hasattr(instance, "dispose"):
                    try:
                        instance.dispose()
                    except Exception:
                        pass  # 忽略释放错误

            self._scoped_instances.clear()
            self._disposed = True

    def __enter__(self) -> "DependencyScope":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.dispose()

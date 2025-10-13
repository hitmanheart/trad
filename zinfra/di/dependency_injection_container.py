#!/usr/bin/env python3
"""依赖注入容器实现

提供服务注册、解析和依赖管理功能
"""

import inspect
import logging
import sys
import threading
from collections.abc import Callable
from enum import Enum
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class LifecycleScope(Enum):
    """生命周期作用域"""

    SINGLETON = "singleton"
    TRANSIENT = "transient"
    SCOPED = "scoped"


class ComponentRegistration:
    """组件注册信息"""

    def __init__(
        self,
        interface: type,
        implementation: type | Callable | None = None,
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
        name: str | None = None,
        instance: Any = None,
        factory: Callable[["Container"], Any] | None = None,
    ):
        self.interface = interface
        self.implementation = implementation
        self.scope = scope
        self.name = name
        self.instance = instance
        self.factory = factory
        self.is_instance = instance is not None


class DICircularDependencyError(Exception):
    """循环依赖异常"""



class DependencyResolutionError(Exception):
    """依赖解析异常"""



class IDependencyScope:
    """依赖作用域接口"""

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析依赖"""
        raise NotImplementedError

    def dispose(self) -> None:
        """释放作用域"""
        raise NotImplementedError

    def __enter__(self) -> "IDependencyScope":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.dispose()


class Container:
    """依赖注入容器"""

    _instance = None
    _instance_lock = threading.Lock()

    def __init__(self):
        self._registrations: dict[str, ComponentRegistration] = {}
        self._singletons: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._resolution_stack: list[str] = []

    @classmethod
    def get_instance(cls) -> "Container":
        """获取容器单例实例"""
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _get_key(self, interface: type, name: str | None = None) -> str:
        """生成注册键"""
        if hasattr(interface, "__qualname__"):
            return f"{interface.__module__}.{interface.__qualname__}:{name or ''}"
        if hasattr(interface, "__name__"):
            return (
                f"{getattr(interface, '__module__', 'unknown')}"
                f".{getattr(interface, '__name__', str(interface))}"
                f":{name or ''}"
            )
        return f"{interface!s}:{name or ''}"

    def register(
        self,
        interface: type,
        implementation: type | Callable | None = None,
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
        name: str | None = None,
        instance: Any = None,
        factory: Callable[["Container"], Any] | None = None,
        allow_override: bool = False,
    ) -> None:
        """注册组件"""
        with self._lock:
            key = self._get_key(interface, name)

            if key in self._registrations:
                if not allow_override:
                    logger.warning(
                        f"组件 '{getattr(interface, '__name__', str(interface))}' "
                        f"已注册，拒绝重复注册",
                    )
                    raise ValueError(
                        f"组件 {getattr(interface, '__name__', str(interface))} 已注册",
                    )
                if key in self._singletons:
                    logger.debug(
                        f"清理组件 '{getattr(interface, '__name__', str(interface))}' 的旧单例实例",
                    )
                    del self._singletons[key]
                logger.info(
                    f"覆盖注册组件 '{getattr(interface, '__name__', str(interface))}'",
                )

            registration = ComponentRegistration(
                interface,
                implementation,
                scope,
                name,
                instance,
                factory,
            )
            self._registrations[key] = registration
            logger.debug(
                f"成功注册组件 '{getattr(interface, '__name__', str(interface))}' "
                f"(allow_override={allow_override})",
            )

            if scope == LifecycleScope.SINGLETON and instance is not None:
                self._singletons[key] = instance

    def register_instance(
        self,
        interface: type,
        instance: Any,
        name: str | None = None,
        allow_override: bool = False,
    ) -> None:
        """注册实例"""
        self.register(
            interface=interface,
            instance=instance,
            scope=LifecycleScope.SINGLETON,
            name=name,
            allow_override=allow_override,
        )

    def register_factory(
        self,
        interface: type,
        factory: Callable[["Container"], Any],
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
        name: str | None = None,
        allow_override: bool = False,
    ) -> None:
        """注册工厂方法"""
        self.register(
            interface=interface,
            factory=factory,
            scope=scope,
            name=name,
            allow_override=allow_override,
        )

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析依赖"""
        key = self._get_key(interface, name)

        if key in self._resolution_stack:
            chain = " -> ".join(self._resolution_stack)
            raise DICircularDependencyError(
                f"检测到循环依赖: {chain} -> {getattr(interface, '__name__', str(interface))}",
            )

        with self._lock:
            if key not in self._registrations:
                # 尝试按接口类型查找
                for reg_key, registration in self._registrations.items():
                    if registration.interface == interface and registration.name is None:
                        key = reg_key
                        break
                else:
                    raise DependencyResolutionError(
                        f"未注册的组件: {getattr(interface, '__name__', str(interface))}",
                    )

            registration = self._registrations[key]

            # 如果是实例注册，直接返回
            if registration.is_instance:
                return registration.instance

            # 如果是单例且已创建，返回缓存实例
            if registration.scope == LifecycleScope.SINGLETON:
                if key in self._singletons:
                    return self._singletons[key]

            # 创建新实例
            try:
                self._resolution_stack.append(key)
                instance = self._create_instance(registration)

                if registration.scope == LifecycleScope.SINGLETON:
                    self._singletons[key] = instance
                return instance
            finally:
                if key in self._resolution_stack:
                    self._resolution_stack.remove(key)

    def is_registered(self, interface: type, name: str | None = None) -> bool:
        """检查是否已注册"""
        key = self._get_key(interface, name)
        return key in self._registrations

    def get_registrations(self, interface: type | None = None) -> list[dict[str, Any]]:
        """获取注册信息"""
        registrations = []
        for _, reg in self._registrations.items():
            if interface is None or reg.interface == interface:
                registrations.append(
                    {
                        "interface": getattr(reg.interface, "__name__", str(reg.interface)),
                        "implementation": (
                            reg.implementation.__name__
                            if reg.implementation and hasattr(reg.implementation, "__name__")
                            else "Factory"
                            if reg.factory
                            else "Instance"
                        ),
                        "scope": reg.scope.value,
                        "name": reg.name,
                        "is_instance": reg.is_instance,
                    },
                )
        return registrations

    def create_scope(self) -> "DependencyScope":
        """创建依赖作用域"""
        return DependencyScope(self)

    def validate_dependencies(self) -> list[str]:
        """验证依赖关系"""
        issues = []
        for _key, registration in self._registrations.items():
            if registration.is_instance or registration.factory:
                continue

            if not inspect.isclass(registration.implementation):
                continue

            try:
                sig = inspect.signature(registration.implementation.__init__)
                for param_name, param in sig.parameters.items():
                    if param_name == "self":
                        continue

                    if param.annotation != inspect.Parameter.empty:
                        annotation = param.annotation
                        if isinstance(annotation, str):
                            # 尝试解析字符串类型注解
                            module = inspect.getmodule(registration.implementation)
                            if module and hasattr(module, annotation):
                                annotation = getattr(module, annotation)
                            else:
                                # 在所有模块中查找
                                for _module_name, module_obj in sys.modules.items():
                                    if module_obj and hasattr(module_obj, annotation):
                                        annotation = getattr(module_obj, annotation)
                                        break
                                else:
                                    issues.append(
                                        f"无法解析依赖类型 {param.annotation} "
                            f"for {registration.interface.__name__}",
                                    )
                                    continue

                        if not self.is_registered(annotation):
                            if param.default == inspect.Parameter.empty:
                                issues.append(
                                    f"组件 {registration.interface.__name__} 的依赖 "
                                    f"{annotation.__name__} 未注册",
                                )
            except Exception as e:
                issues.append(f"验证组件 {registration.interface.__name__} 时出错: {e!s}")

        return issues

    def clear(self) -> None:
        """清空容器"""
        with self._lock:
            self._registrations.clear()
            self._singletons.clear()
            self._resolution_stack.clear()

    def _create_instance(self, registration: ComponentRegistration) -> Any:
        """创建实例"""
        if registration.factory:
            return registration.factory(self)

        if not inspect.isclass(registration.implementation):
            # 如果不是类，尝试直接调用
            if callable(registration.implementation):
                return registration.implementation()
            raise DependencyResolutionError(
                f"无法创建实例: {registration.implementation} 不是可调用对象",
            )

        # 获取构造函数签名
        sig = inspect.signature(registration.implementation.__init__)
        kwargs = {}

        for param_name, param in sig.parameters.items():
            if param_name == "self":
                continue

            if param.annotation != inspect.Parameter.empty:
                annotation = param.annotation
                if isinstance(annotation, str):
                    # 尝试解析字符串类型注解
                    module = inspect.getmodule(registration.implementation)
                    if module and hasattr(module, annotation):
                        annotation = getattr(module, annotation)
                    else:
                        # 在所有模块中查找
                        for _module_name, module_obj in sys.modules.items():
                            if module_obj and hasattr(module_obj, annotation):
                                annotation = getattr(module_obj, annotation)
                                break
                        else:
                            # 无法解析类型注解
                            raise DependencyResolutionError(
                                f"无法解析依赖类型 {param.annotation} "
                        f"for {registration.interface.__name__}",
                            )

                try:
                    dependency = self.resolve(annotation)
                    kwargs[param_name] = dependency
                except DICircularDependencyError:
                    # 重新抛出循环依赖异常
                    raise
                except DependencyResolutionError as e:
                    if param.default == inspect.Parameter.empty:
                        param_name = (
                            param.annotation
                            if isinstance(param.annotation, str)
                            else getattr(param.annotation, "__name__", str(param.annotation))
                        )
                        error_msg = (
                            f"无法解析组件 {registration.interface.__name__} 的依赖 {param_name}"
                        )
                        raise DependencyResolutionError(error_msg) from e

        return registration.implementation(**kwargs)


class DependencyScope(IDependencyScope):
    """依赖作用域实现"""

    def __init__(self, container: Container):
        self._container = container
        self._scoped_instances: dict[str, Any] = {}
        self._disposed = False

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析依赖"""
        if self._disposed:
            raise DependencyResolutionError("作用域已释放")
        return self._container.resolve(interface, name)

    def dispose(self) -> None:
        """释放作用域"""
        if not self._disposed:
            self._scoped_instances.clear()
            self._disposed = True

    def __enter__(self) -> "DependencyScope":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.dispose()


# 全局容器实例
_global_container = None


def get_container() -> Container:
    """获取全局容器实例"""
    global _global_container
    if _global_container is None:
        _global_container = Container()
    return _global_container

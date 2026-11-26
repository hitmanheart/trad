"""依赖注入容器实现

提供服务注册、解析和依赖管理功能。
"""

import inspect
import logging
import threading
from collections.abc import Callable
from enum import Enum
from types import TracebackType
from typing import TypedDict, TypeVar, cast

logger = logging.getLogger(__name__)
T = TypeVar("T")


class RegistrationInfo(TypedDict):
    interface: str
    implementation: str
    scope: str
    name: str | None
    is_instance: bool


class ContainerDiagnostics(TypedDict):
    registrations_count: int
    singletons_count: int
    registration_keys: list[str]


CONTAINER_FACTORY_EXECUTION_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
)


class LifecycleScope(Enum):
    """生命周期作用域"""

    TRANSIENT = "transient"
    SINGLETON = "singleton"
    SCOPED = "scoped"


class ComponentRegistration:
    """组件注册信息"""

    def __init__(
        self,
        interface: type | str,
        implementation: type | Callable[..., object] | None = None,
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
        name: str | None = None,
        instance: object = None,
        factory: Callable[["Container"], object] | None = None,
    ) -> None:
        self.interface = interface
        self.implementation = implementation
        self.scope = scope
        self.name = name
        self.instance = instance
        self.factory = factory
        self.is_instance = instance is not None


class CircularDependencyError(Exception):
    """循环依赖异常"""


class DependencyResolutionError(Exception):
    """依赖解析异常"""


class IDependencyScope:
    """依赖作用域接口"""

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析组件"""
        raise NotImplementedError

    def dispose(self) -> None:
        """释放资源"""
        raise NotImplementedError

    def __enter__(self) -> "IDependencyScope":
        raise NotImplementedError

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        raise NotImplementedError


class Container:
    """依赖注入容器"""

    _instance = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        self._registrations: dict[str, ComponentRegistration] = {}
        self._singletons: dict[str, object] = {}
        self._resolution_stack: list[str] = []  # 用于检测循环依赖
        self._application_bootstrapped = False
        self._lock = threading.RLock()

    @classmethod
    def get_instance(cls) -> "Container":
        """获取单例实例"""
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def clear_instance(cls) -> None:
        """清除单例实例"""
        with cls._instance_lock:
            if cls._instance is not None:
                cls._instance.clear()
                cls._instance = None

    def _get_key(self, interface: type | str, name: str | None = None) -> str:
        """获取注册键"""
        # 处理字符串类型的interface
        if isinstance(interface, str):
            return f"{interface}:{name or ''}"

        # 处理Union类型和其他特殊类
        if hasattr(interface, "__qualname__"):
            return f"{interface.__module__}.{interface.__qualname__}:{name or ''}"
        if hasattr(interface, "__name__"):
            return (
                f"{getattr(interface, '__module__', 'unknown')}.{interface.__name__}:{name or ''}"
            )
        # 对于Union类型等特殊类型，使用字符串表示
        return f"{getattr(interface, '__module__', 'unknown')}.{interface!s}:{name or ''}"

    def register(
        self,
        interface: type | str,
        implementation: type | Callable[..., object] | None = None,
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
        name: str | None = None,
        instance: object = None,
        factory: Callable[["Container"], object] | None = None,
        allow_override: bool = False,
    ) -> None:
        """注册组件"""
        with self._lock:
            # 验证scope参数
            if isinstance(scope, str):
                # 如果传入字符串，尝试转换为枚举
                try:
                    scope = LifecycleScope(scope)
                except ValueError as e:
                    raise ValueError(f"无效的作用域: {scope}") from e
            elif not isinstance(scope, LifecycleScope):
                raise ValueError(f"作用域必须是LifecycleScope枚举或有效字符串: {scope}")

            key = self._get_key(interface, name)

            # 检查是否已注册
            if key in self._registrations:
                interface_name = getattr(interface, "__name__", str(interface))
                if not allow_override:
                    logger.warning("组件 '%s' 已注册，拒绝重复注册", interface_name)
                    raise ValueError(f"组件 {interface_name} 已注册")
                # 如果允许覆盖，清理旧的单例实例
                if key in self._singletons:
                    logger.debug("清理组件 '%s' 的旧单例实例", interface_name)
                    del self._singletons[key]
                logger.info("覆盖注册组件 '%s'", interface_name)

            # 创建注册信息
            registration = ComponentRegistration(
                interface,
                implementation,
                scope,
                name,
                instance,
                factory,
            )
            self._registrations[key] = registration
            interface_name = getattr(interface, "__name__", str(interface))
            logger.debug("成功注册组件 '%s' (allow_override=%s)", interface_name, allow_override)

            # 如果是单例实例，直接缓存
            if scope == LifecycleScope.SINGLETON and instance is not None:
                self._singletons[key] = instance

    def register_instance(
        self,
        interface: type | str,
        instance: object,
        name: str | None = None,
        allow_override: bool = False,
    ) -> None:
        """注册实例（兼容方法）"""
        self.register(
            interface=interface,
            instance=instance,
            scope=LifecycleScope.SINGLETON,
            name=name,
            allow_override=allow_override,
        )

    def register_factory(
        self,
        interface: type | str,
        factory: Callable[["Container"], object],
        scope: LifecycleScope = LifecycleScope.TRANSIENT,
        name: str | None = None,
        allow_override: bool = False,
    ) -> None:
        """注册工厂方法（兼容方法）"""
        self.register(
            interface=interface,
            factory=factory,
            scope=scope,
            name=name,
            allow_override=allow_override,
        )

    def is_registered(self, interface: type | str, name: str | None = None) -> bool:
        """Return True if a registration exists for the given key (no instantiation)."""
        key = self._get_key(interface, name)
        with self._lock:
            return key in self._registrations

    def resolve(self, interface: type[T] | str, name: str | None = None) -> T:
        """解析组件"""
        # 处理字符串类型的interface
        if isinstance(interface, str):
            # 对于字符串类型，直接使用字符串作为键
            key = f"{interface}:{name or ''}"
            interface_name = interface
        else:
            key = self._get_key(interface, name)
            interface_name = getattr(interface, "__name__", str(interface))

        with self._lock:
            # The shared stack is valid only while this thread owns the resolution lock.
            if key in self._resolution_stack:
                chain = " -> ".join(self._resolution_stack)
                raise CircularDependencyError(f"检测到循环依赖: {chain} -> {interface_name}")

            # 检查注册
            if key not in self._registrations:
                # 对于字符串类型，尝试直接查找
                if isinstance(interface, str):
                    # 尝试不带名称的查找
                    alt_key = f"{interface}:"
                    if alt_key in self._registrations:
                        key = alt_key
                    else:
                        raise DependencyResolutionError(f"未注册的组件: {interface}")
                else:
                    # 尝试按类型解析
                    for reg_key, registration in self._registrations.items():
                        if registration.interface == interface and registration.name is None:
                            key = reg_key
                            break
                    else:
                        raise DependencyResolutionError(f"未注册的组件: {interface_name}")

            registration = self._registrations[key]

            # 处理实例
            if registration.is_instance:
                return cast(T, registration.instance)

            # 检查单例
            if registration.scope == LifecycleScope.SINGLETON:
                if key in self._singletons:
                    return cast(T, self._singletons[key])

            # 添加到解析栈
            self._resolution_stack.append(key)

            try:
                # 创建实例
                instance = self._create_instance(registration)

                # 缓存单例
                if registration.scope == LifecycleScope.SINGLETON:
                    self._singletons[key] = instance

                return cast(T, instance)
            finally:
                # 从解析栈移除
                self._resolution_stack.remove(key)

    def try_resolve(self, interface: type[T] | str, name: str | None = None) -> T | None:
        """Best-effort resolve.

        语义：仅在"未注册组件"时返回 None；其余错误（循环依赖、工厂异常等）保持 fail-fast。
        用于替代历史上的 `service_locator.try_get`（后者会吞掉所有异常，容易隐藏真实问题）。
        """
        try:
            return self.resolve(interface, name)
        except DependencyResolutionError:
            return None

    def has(self, interface: type | str, name: str | None = None) -> bool:
        """检查组件是否已注册（别名方法）"""
        return self.is_registered(interface, name)

    def is_application_bootstrapped(self) -> bool:
        """Return whether the complete application composition root succeeded."""
        with self._lock:
            return self._application_bootstrapped

    def mark_application_bootstrapped(self) -> None:
        """Mark a successful complete application composition root."""
        with self._lock:
            self._application_bootstrapped = True

    def get_registrations(self, interface: type | None = None) -> list[RegistrationInfo]:
        """获取注册信息"""
        registrations: list[RegistrationInfo] = []

        for _key, reg in self._registrations.items():
            if interface is None or reg.interface == interface:
                # 获取接口名称
                interface_name = getattr(reg.interface, "__name__", str(reg.interface))
                # 获取实现名称
                impl_name = getattr(reg.implementation, "__name__", str(reg.implementation))
                registrations.append(
                    {
                        "interface": interface_name,
                        "implementation": impl_name if reg.implementation else "Factory",
                        "scope": reg.scope.value,
                        "name": reg.name,
                        "is_instance": reg.is_instance,
                    },
                )

        return registrations

    def get_registration_specs(self) -> list[tuple[type | str, str | None]]:
        """获取已注册接口与名称的契约快照。"""
        with self._lock:
            return [(reg.interface, reg.name) for reg in self._registrations.values()]

    def get_registration_keys(self) -> list[str]:
        """获取内部注册键快照（只读诊断用途）。"""
        with self._lock:
            return list(self._registrations.keys())

    def get_singleton_count(self) -> int:
        """获取单例实例数量。"""
        with self._lock:
            return len(self._singletons)

    def get_diagnostics(self) -> ContainerDiagnostics:
        """获取容器只读诊断信息。"""
        with self._lock:
            return {
                "registrations_count": len(self._registrations),
                "singletons_count": len(self._singletons),
                "registration_keys": list(self._registrations.keys()),
            }

    def create_scope(self) -> "DependencyScope":
        """创建依赖作用域"""
        return DependencyScope(self)

    def validate_dependencies(self) -> list[str]:
        """验证依赖关系"""
        errors = []

        for _key, registration in self._registrations.items():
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
                                    # 如果无法解析, 使用字符串作为键
                                    param_key = annotation
                                    if (
                                        param_key not in self._registrations
                                        and param.default == inspect.Parameter.empty
                                    ):
                                        # 修复行过长问题
                                        interface_name = getattr(
                                            registration.interface,
                                            "__name__",
                                            str(registration.interface),
                                        )
                                        error_msg = (
                                            f"组件 {interface_name} 的依赖{annotation} 未注册"
                                        )
                                        errors.append(error_msg)
                                    continue

                            param_key = self._get_key(annotation)
                            if (
                                param_key not in self._registrations
                                and param.default == inspect.Parameter.empty
                            ):
                                param_name_str = (
                                    annotation
                                    if isinstance(param.annotation, str)
                                    else getattr(annotation, "__name__", str(annotation))
                                )
                                # 获取接口名称
                                interface_name = getattr(
                                    registration.interface,
                                    "__name__",
                                    str(registration.interface),
                                )
                                error_msg = f"组件 {interface_name} 的依赖{param_name_str} 未注册"
                                errors.append(error_msg)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                # 获取接口名称
                interface_name = getattr(
                    registration.interface,
                    "__name__",
                    str(registration.interface),
                )
                error_msg = f"验证组件 {interface_name} 时出错: {e!s}"
                errors.append(error_msg)

        return errors

    def clear(self) -> None:
        """清除所有注册"""
        with self._lock:
            self._registrations.clear()
            self._singletons.clear()
            self._resolution_stack.clear()
            self._application_bootstrapped = False

    def _create_instance(self, registration: ComponentRegistration) -> object:
        """创建组件实例"""
        if registration.factory:
            try:
                result = registration.factory(self)
                # 验证工厂方法返回的实例类型（best-effort）。
                #
                # 约束：
                # - 对于 str key：无法用 isinstance 做有意义的校验（type(str_key)=str），跳过；
                # - 对于非 @runtime_checkable 的 Protocol：isinstance 会抛 TypeError，跳过；
                # - 其他情况：尽量做类型校验，尽早暴露 wiring 错误。
                if not isinstance(registration.interface, str):
                    interface_type = (
                        registration.interface
                        if isinstance(registration.interface, type)
                        else type(registration.interface)
                    )
                    try:
                        if not isinstance(result, interface_type):
                            interface_name = getattr(
                                registration.interface,
                                "__name__",
                                str(registration.interface),
                            )
                            raise ValueError(
                                f"工厂方法返回的实例类型{type(result).__name__} "
                                f"不匹配接口类型{interface_name}",
                            )
                    except TypeError:
                        # Protocol without @runtime_checkable (or other typing constructs)
                        pass
                return result
            except ValueError:
                raise
            except CONTAINER_FACTORY_EXECUTION_EXCEPTIONS as e:
                raise ValueError(f"工厂方法执行失败: {e!s}") from e

        if not inspect.isclass(registration.implementation):
            # 如果是函数，直接调用
            if registration.implementation is not None:
                return registration.implementation()
            raise ValueError("Implementation is None")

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
                        # 如果在当前模块找不到, 尝试在全局命名空间中查找
                        import sys

                        for _module_name, module_obj in sys.modules.items():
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
                        param_name_str = (
                            param.annotation
                            if isinstance(param.annotation, str)
                            else getattr(param.annotation, "__name__", str(annotation))
                        )
                        # 获取接口名称
                        interface_name = getattr(
                            registration.interface,
                            "__name__",
                            str(registration.interface),
                        )
                        error_msg = f"无法解析组件 {interface_name} 的依赖{param_name_str}"
                        # 修复B904异常处理问题
                        raise DependencyResolutionError(error_msg) from None

        return registration.implementation(**kwargs)


class DependencyScope(IDependencyScope):
    """依赖作用域实现"""

    def __init__(self, container: Container) -> None:
        self._container = container
        self._scoped_instances: dict[str, object] = {}
        self._disposed = False

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """在作用域内解析组件"""
        if self._disposed:
            raise DependencyResolutionError("作用域已释放")

        key = self._container._get_key(interface, name)  # noqa: SLF001

        # 检查作用域缓存
        if key in self._scoped_instances:
            return cast(T, self._scoped_instances[key])

        # 从容器解析
        instance = self._container.resolve(interface, name)

        # 缓存到作用域
        registration = self._container._registrations.get(key)  # noqa: SLF001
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
                    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                        pass  # 忽略释放错误

            self._scoped_instances.clear()
            self._disposed = True

    def __enter__(self) -> "DependencyScope":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.dispose()

#!/usr/bin/env python3
"""依赖注入容器实现

提供服务注册、解析和依赖管理功能
"""

import inspect
import logging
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

    def is_registered(self, interface: type, name: str | None = None) -> bool:
        """判断组件是否已注册（用于配置/启动阶段的幂等注册）。"""
        key = self._get_key(interface, name)
        with self._lock:
            return key in self._registrations

    def reset(self) -> None:
        """清理容器内的注册与单例缓存（用于测试或重建场景）。"""
        with self._lock:
            self._registrations.clear()
            self._singletons.clear()
            self._resolution_stack.clear()

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析依赖"""
        key = self._get_key(interface, name)

        if key in self._resolution_stack:
            chain = " -> ".join(self._resolution_stack)
            raise DICircularDependencyError(
                f"检测到循环依赖: {chain} -> {getattr(interface, '__name__', str(interface))}",
            )

        self._resolution_stack.append(key)

        try:
            if key not in self._registrations:
                raise DependencyResolutionError(
                    f"组件未注册: {getattr(interface, '__name__', str(interface))}",
                )

            registration = self._registrations[key]

            # 如果已注册实例，直接返回
            if registration.is_instance:
                return registration.instance

            # 单例模式：如果已存在实例，直接返回
            if registration.scope == LifecycleScope.SINGLETON:
                if key in self._singletons:
                    return self._singletons[key]

            # 创建实例
            if registration.factory:
                instance = registration.factory(self)
            elif registration.implementation:
                if callable(registration.implementation):
                    # 如果是可调用对象（类或函数）
                    if inspect.isclass(registration.implementation):
                        # 如果是类，使用依赖注入创建实例
                        instance = self._create_instance_with_injection(
                            registration.implementation,
                        )
                    else:
                        # 如果是函数，直接调用
                        instance = registration.implementation()
                else:
                    raise DependencyResolutionError(
                        f"无效的实现类型: {type(registration.implementation)}",
                    )
            else:
                raise DependencyResolutionError(
                    f"组件没有实现或工厂方法: {getattr(interface, '__name__', str(interface))}",
                )

            # 单例模式：保存实例
            if registration.scope == LifecycleScope.SINGLETON:
                self._singletons[key] = instance

            return instance

        finally:
            self._resolution_stack.pop()

    def get(self, interface: type[T] | str, name: str | None = None) -> T:
        """兼容旧接口的 get 方法。

        - 字符串标识未注册时抛出 ValueError，让调用方走降级逻辑。
        - 类型标识直接复用 resolve。
        """
        if isinstance(interface, str):
            raise ValueError(f"未注册的字符串标识: {interface}")
        return self.resolve(interface, name)

    def _create_instance_with_injection(self, cls: type) -> Any:
        """使用依赖注入创建实例"""
        try:
            # 获取构造函数签名（使用类型上的 __init__ 避免实例 __init__ 绑定问题）
            signature = inspect.signature(getattr(cls, "__init__", object.__init__))
            parameters = signature.parameters

            # 构建参数
            args = {}
            for param_name, param in parameters.items():
                if param_name == "self":
                    continue

                # 尝试从容器解析依赖
                if param.annotation != inspect.Parameter.empty:
                    try:
                        args[param_name] = self.resolve(param.annotation)
                    except DependencyResolutionError:
                        # 如果无法解析，使用默认值
                        if param.default != inspect.Parameter.empty:
                            args[param_name] = param.default
                        else:
                            raise

            return cls(**args)

        except Exception as e:
            logger.error(f"创建实例失败: {cls.__name__}, 错误: {e}")
            raise

    def has(self, interface: type, name: str | None = None) -> bool:
        """检查组件是否已注册"""
        key = self._get_key(interface, name)
        return key in self._registrations

    def unregister(self, interface: type, name: str | None = None) -> None:
        """取消注册组件"""
        with self._lock:
            key = self._get_key(interface, name)
            if key in self._registrations:
                del self._registrations[key]
                if key in self._singletons:
                    del self._singletons[key]
                logger.info(f"取消注册组件: {getattr(interface, '__name__', str(interface))}")

    def create_scope(self) -> "IDependencyScope":
        """创建依赖作用域"""
        return DependencyScope(self)

    def dispose(self) -> None:
        """释放容器资源"""
        with self._lock:
            self._registrations.clear()
            self._singletons.clear()
            self._resolution_stack.clear()
            logger.info("容器资源已释放")


class DependencyScope(IDependencyScope):
    """依赖作用域实现"""

    def __init__(self, container: Container):
        self._container = container
        self._scoped_instances: dict[str, Any] = {}
        self._disposed = False

    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析依赖"""
        if self._disposed:
            raise RuntimeError("作用域已释放")

        key = self._container._get_key(interface, name)

        # 检查作用域内是否已有实例
        if key in self._scoped_instances:
            return self._scoped_instances[key]

        # 从容器解析
        instance = self._container.resolve(interface, name)

        # 如果是作用域实例，保存到作用域
        registration = self._container._registrations.get(key)
        if registration and registration.scope == LifecycleScope.SCOPED:
            self._scoped_instances[key] = instance

        return instance

    def dispose(self) -> None:
        """释放作用域资源"""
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

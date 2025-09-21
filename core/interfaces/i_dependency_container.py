"""依赖注入容器接口定义

定义统一的依赖注入抽象接口, 支持组件生命周期管理和依赖解析.
通过依赖注入实现控制反转, 消除循环依赖问题.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from enum import Enum
from typing import Any, TypeVar

T = TypeVar("T")


class LifecycleScope(Enum):
    """组件生命周期范围"""

    SINGLETON = "singleton"  # 单例模式
    TRANSIENT = "transient"  # 每次创建新实例
    SCOPED = "scoped"  # 作用域内单例


class IDependencyContainer(ABC):
    """依赖注入容器接口

    定义统一的依赖注入抽象, 支持:
    - 组件注册与解析
    - 生命周期管理
    - 循环依赖检测
    - 配置注入
    """

    @abstractmethod
    def register(
        self,
        interface: type[T],
        implementation: type[T] | Callable[[], T],
        scope: LifecycleScope = LifecycleScope.SINGLETON,
        name: str | None = None,
    ) -> "IDependencyContainer":
        """注册组件

        Args:
            interface: 接口类型
            implementation: 实现类型或工厂函数
            scope: 生命周期范围
            name: 组件名称, 用于多实现区分

        Returns:
            容器实例, 支持链式调用
        """
        pass

    @abstractmethod
    def register_instance(
        self, interface: type[T], instance: T, name: str | None = None
    ) -> "IDependencyContainer":
        """注册实例

        Args:
            interface: 接口类型
            instance: 实例对象
            name: 组件名称

        Returns:
            容器实例, 支持链式调用
        """
        pass

    @abstractmethod
    def register_factory(
        self,
        interface: type[T],
        factory: Callable[["IDependencyContainer"], T],
        scope: LifecycleScope = LifecycleScope.SINGLETON,
        name: str | None = None,
    ) -> "IDependencyContainer":
        """注册工厂函数

        Args:
            interface: 接口类型
            factory: 工厂函数, 接受容器参数
            scope: 生命周期范围
            name: 组件名称

        Returns:
            容器实例, 支持链式调用
        """
        pass

    @abstractmethod
    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """解析组件

        Args:
            interface: 接口类型
            name: 组件名称

        Returns:
            组件实例

        Raises:
            DependencyResolutionError: 解析失败
        """
        pass

    @abstractmethod
    def try_resolve(self, interface: type[T], name: str | None = None) -> T | None:
        """尝试解析组件

        Args:
            interface: 接口类型
            name: 组件名称

        Returns:
            组件实例, 失败返回None
        """
        pass

    @abstractmethod
    def is_registered(self, interface: type, name: str | None = None) -> bool:
        """检查组件是否已注册

        Args:
            interface: 接口类型
            name: 组件名称

        Returns:
            是否已注册
        """
        pass

    @abstractmethod
    def get_registrations(self, interface: type | None = None) -> list[dict[str, Any]]:
        """获取注册信息

        Args:
            interface: 接口类型, None表示获取所有

        Returns:
            注册信息列表
        """
        pass

    @abstractmethod
    def create_scope(self) -> "IDependencyScope":
        """创建依赖作用域

        Returns:
            依赖作用域实例
        """
        pass

    @abstractmethod
    def validate_dependencies(self) -> list[str]:
        """验证依赖关系

        Returns:
            错误信息列表, 空列表表示验证通过
        """
        pass

    @abstractmethod
    def clear(self) -> None:
        """清除所有注册"""
        pass


class IDependencyScope(ABC):
    """依赖作用域接口

    定义作用域内的依赖管理, 支持作用域生命周期.
    """

    @abstractmethod
    def resolve(self, interface: type[T], name: str | None = None) -> T:
        """在作用域内解析组件

        Args:
            interface: 接口类型
            name: 组件名称

        Returns:
            组件实例
        """
        pass

    @abstractmethod
    def dispose(self) -> None:
        """释放作用域资"""
        pass

    @abstractmethod
    def __enter__(self) -> "IDependencyScope":
        """进入作用域"""
        pass

    @abstractmethod
    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """退出作用域"""
        pass


class DependencyResolutionError(Exception):
    """依赖解析异常"""

    pass


class CircularDependencyError(DependencyResolutionError):
    """循环依赖异常"""

    pass

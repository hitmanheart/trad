#!/usr/bin/env python3
"""服务容器抽象接口

定义依赖注入容器的标准契约，解决DI相关的循环依赖问题。
提供服务注册、解析、生命周期管理的抽象接口。

设计原则：
1. 零依赖 - 不依赖任何具体实现
2. 抽象优先 - 面向接口编程  
3. 类型安全 - 完整的类型注解
4. 生命周期管理 - 支持单例、瞬态等模式

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from enum import Enum
from typing import Any, Protocol, TypeVar

# 类型变量
T = TypeVar("T")


class ServiceScope(Enum):
    """服务生命周期范围"""

    SINGLETON = "singleton"  # 单例
    TRANSIENT = "transient"  # 瞬态
    SCOPED = "scoped"        # 作用域
    FACTORY = "factory"      # 工厂


class IServiceContainer(Protocol[T]):
    """服务容器协议接口
    
    定义依赖注入容器的基本契约。
    """

    def register(
        self,
        interface: type[T] | str,
        implementation: type[T] | T | Callable,
        scope: ServiceScope = ServiceScope.SINGLETON,
        name: str | None = None,
    ) -> "IServiceContainer":
        """注册服务
        
        Args:
            interface: 服务接口类型或名称
            implementation: 服务实现类、实例或工厂函数
            scope: 服务生命周期范围
            name: 服务名称（可选）
            
        Returns:
            容器实例，支持链式调用

        """
        ...

    def get(self, interface: type[T] | str, name: str | None = None) -> T | None:
        """获取服务实例
        
        Args:
            interface: 服务接口类型或名称
            name: 服务名称（可选）
            
        Returns:
            服务实例或None

        """
        ...

    def resolve(self, service_type: type[T]) -> T:
        """解析服务实例（带依赖注入）
        
        Args:
            service_type: 服务类型
            
        Returns:
            服务实例
            
        Raises:
            ServiceResolutionError: 解析失败时

        """
        ...


class IServiceContainerRegistry(ABC):
    """服务容器注册表抽象接口
    
    管理服务的注册信息和元数据。
    """

    @abstractmethod
    def register_service(
        self,
        interface: type | str,
        implementation: type | Any | Callable,
        scope: ServiceScope = ServiceScope.SINGLETON,
        name: str | None = None,
        dependencies: list[str] | None = None,
    ) -> bool:
        """注册服务
        
        Args:
            interface: 服务接口
            implementation: 服务实现
            scope: 生命周期范围
            name: 服务名称
            dependencies: 依赖列表
            
        Returns:
            是否注册成功

        """

    @abstractmethod
    def get_registration(
        self, interface: type | str, name: str | None = None,
    ) -> dict[str, Any] | None:
        """获取服务注册信息
        
        Args:
            interface: 服务接口
            name: 服务名称
            
        Returns:
            注册信息字典或None

        """

    @abstractmethod
    def list_registrations(self) -> list[dict[str, Any]]:
        """列出所有注册信息
        
        Returns:
            注册信息列表

        """


class IServiceResolver(ABC):
    """服务解析器抽象接口
    
    负责服务实例的创建和依赖注入。
    """

    @abstractmethod
    def resolve(self, interface: type | str, name: str | None = None) -> Any | None:
        """解析服务实例
        
        Args:
            interface: 服务接口
            name: 服务名称
            
        Returns:
            服务实例或None

        """

    @abstractmethod
    def can_resolve(self, interface: type | str, name: str | None = None) -> bool:
        """检查是否可以解析指定服务
        
        Args:
            interface: 服务接口
            name: 服务名称
            
        Returns:
            是否可以解析

        """


class ILifecycleManager(ABC):
    """生命周期管理器抽象接口
    
    管理服务实例的生命周期。
    """

    @abstractmethod
    def create_instance(self, registration: dict[str, Any], **kwargs) -> Any:
        """创建服务实例
        
        Args:
            registration: 服务注册信息
            **kwargs: 创建参数
            
        Returns:
            服务实例

        """

    @abstractmethod
    def get_singleton(self, key: str) -> Any | None:
        """获取单例实例
        
        Args:
            key: 单例键
            
        Returns:
            单例实例或None

        """

    @abstractmethod
    def set_singleton(self, key: str, instance: Any) -> None:
        """设置单例实例
        
        Args:
            key: 单例键
            instance: 实例对象

        """


class IDependencyInjector(ABC):
    """依赖注入器抽象接口
    
    处理构造函数和属性的依赖注入。
    """

    @abstractmethod
    def inject_constructor(self, service_type: type, container: "IServiceContainer") -> Any:
        """构造函数依赖注入
        
        Args:
            service_type: 服务类型
            container: 服务容器
            
        Returns:
            服务实例

        """

    @abstractmethod
    def inject_properties(self, instance: Any, container: "IServiceContainer") -> None:
        """属性依赖注入
        
        Args:
            instance: 服务实例
            container: 服务容器

        """


# I/O 对齐矩阵
class ServiceContainerContract:
    """服务容器契约定义
    
    定义服务容器的输入输出契约。
    """

    # 注册服务契约
    REGISTER_INPUT = {
        "interface": type | str,  # 必需，服务接口
        "implementation": type | Any | Callable,  # 必需，服务实现
        "scope": ServiceScope,  # 可选，默认单例
        "name": str | None,  # 可选，服务名称
    }

    REGISTER_OUTPUT = {
        "success": "IServiceContainer",  # 返回容器实例
    }

    # 获取服务契约
    GET_INPUT = {
        "interface": type | str,  # 必需，服务接口
        "name": str | None,  # 可选，服务名称
    }

    GET_OUTPUT = {
        "success": Any | None,  # 成功时返回服务实例
        "failure": None,  # 失败时返回None
    }


# 异常定义
class ServiceContainerError(Exception):
    """服务容器异常基类"""



class ServiceRegistrationError(ServiceContainerError):
    """服务注册异常"""



class ServiceResolutionError(ServiceContainerError):
    """服务解析异常"""



class CircularDependencyError(ServiceContainerError):
    """循环依赖异常"""



class ServiceNotRegisteredError(ServiceContainerError):
    """服务未注册异常"""


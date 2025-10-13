#!/usr/bin/env python3
"""服务定位器抽象接口

定义服务定位器的标准契约，提供统一的服务查找和获取机制。
解决服务定位相关的循环依赖问题。

设计原则：
1. 零依赖 - 不依赖任何具体实现
2. 抽象优先 - 面向接口编程
3. 类型安全 - 完整的类型注解
4. 缓存优化 - 支持服务实例缓存

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from typing import Any, Protocol, TypeVar

# 类型变量
T = TypeVar("T")


class IServiceLocator(Protocol[T]):
    """服务定位器协议接口
    
    定义服务查找和获取的基本契约。
    """

    def get_service(self, service_type: type[T] | str, name: str | None = None) -> T | None:
        """获取服务实例
        
        Args:
            service_type: 服务类型或名称
            name: 服务名称（可选）
            
        Returns:
            服务实例或None

        """
        ...

    def get_required_service(self, service_type: type[T] | str, name: str | None = None) -> T:
        """获取必需的服务实例
        
        Args:
            service_type: 服务类型或名称
            name: 服务名称（可选）
            
        Returns:
            服务实例
            
        Raises:
            ServiceNotFoundError: 服务未找到时

        """
        ...

    def has_service(self, service_type: type | str, name: str | None = None) -> bool:
        """检查是否存在指定服务
        
        Args:
            service_type: 服务类型或名称
            name: 服务名称（可选）
            
        Returns:
            是否存在服务

        """
        ...


class IServiceProvider(ABC):
    """服务提供者抽象接口
    
    负责服务的提供和管理。
    """

    @abstractmethod
    def provide_service(self, service_type: type | str, **kwargs) -> Any | None:
        """提供服务实例
        
        Args:
            service_type: 服务类型或名称
            **kwargs: 创建参数
            
        Returns:
            服务实例或None

        """

    @abstractmethod
    def can_provide(self, service_type: type | str) -> bool:
        """检查是否可以提供指定服务
        
        Args:
            service_type: 服务类型或名称
            
        Returns:
            是否可以提供

        """


class IServiceCache(ABC):
    """服务缓存抽象接口
    
    管理服务实例的缓存。
    """

    @abstractmethod
    def get_cached_service(self, key: str) -> Any | None:
        """获取缓存的服务实例
        
        Args:
            key: 缓存键
            
        Returns:
            缓存的服务实例或None

        """

    @abstractmethod
    def cache_service(self, key: str, service: Any, ttl: int | None = None) -> None:
        """缓存服务实例
        
        Args:
            key: 缓存键
            service: 服务实例
            ttl: 生存时间（秒），None表示永不过期

        """

    @abstractmethod
    def remove_cached_service(self, key: str) -> bool:
        """移除缓存的服务实例
        
        Args:
            key: 缓存键
            
        Returns:
            是否成功移除

        """

    @abstractmethod
    def clear_cache(self) -> None:
        """清空所有缓存"""


class IServiceDiscovery(ABC):
    """服务发现抽象接口
    
    负责服务的发现和注册。
    """

    @abstractmethod
    def discover_services(self, service_type: type | str) -> list[dict[str, Any]]:
        """发现指定类型的服务
        
        Args:
            service_type: 服务类型或名称
            
        Returns:
            服务信息列表

        """

    @abstractmethod
    def register_service_provider(self, provider: IServiceProvider) -> bool:
        """注册服务提供者
        
        Args:
            provider: 服务提供者
            
        Returns:
            是否注册成功

        """

    @abstractmethod
    def unregister_service_provider(self, provider: IServiceProvider) -> bool:
        """注销服务提供者
        
        Args:
            provider: 服务提供者
            
        Returns:
            是否注销成功

        """


class IServiceHealthChecker(ABC):
    """服务健康检查器抽象接口
    
    检查服务的健康状态。
    """

    @abstractmethod
    def check_service_health(self, service: Any) -> bool:
        """检查服务健康状态
        
        Args:
            service: 服务实例
            
        Returns:
            是否健康

        """

    @abstractmethod
    def get_unhealthy_services(self) -> list[str]:
        """获取不健康的服务列表
        
        Returns:
            不健康服务的名称列表

        """


class IServiceMetrics(ABC):
    """服务指标抽象接口
    
    收集和报告服务使用指标。
    """

    @abstractmethod
    def record_service_access(self, service_type: str, access_time: float) -> None:
        """记录服务访问
        
        Args:
            service_type: 服务类型
            access_time: 访问时间

        """

    @abstractmethod
    def get_service_metrics(self, service_type: str) -> dict[str, Any]:
        """获取服务指标
        
        Args:
            service_type: 服务类型
            
        Returns:
            服务指标字典

        """


# I/O 对齐矩阵
class ServiceLocatorContract:
    """服务定位器契约定义
    
    定义服务定位器的输入输出契约。
    """

    # 获取服务契约
    GET_SERVICE_INPUT = {
        "service_type": type | str,  # 必需，服务类型
        "name": str | None,  # 可选，服务名称
    }

    GET_SERVICE_OUTPUT = {
        "success": Any | None,  # 成功时返回服务实例
        "failure": None,  # 失败时返回None
    }

    # 获取必需服务契约
    GET_REQUIRED_SERVICE_INPUT = {
        "service_type": type | str,  # 必需，服务类型
        "name": str | None,  # 可选，服务名称
    }

    GET_REQUIRED_SERVICE_OUTPUT = {
        "success": Any,  # 成功时返回服务实例
        "failure": "ServiceNotFoundError",  # 失败时抛出异常
    }

    # 检查服务存在契约
    HAS_SERVICE_INPUT = {
        "service_type": type | str,  # 必需，服务类型
        "name": str | None,  # 可选，服务名称
    }

    HAS_SERVICE_OUTPUT = {
        "result": bool,  # 返回布尔值
    }


# 异常定义
class ServiceLocatorError(Exception):
    """服务定位器异常基类"""



class ServiceNotFoundError(ServiceLocatorError):
    """服务未找到异常"""



class ServiceProviderError(ServiceLocatorError):
    """服务提供者异常"""



class ServiceCacheError(ServiceLocatorError):
    """服务缓存异常"""



class ServiceDiscoveryError(ServiceLocatorError):
    """服务发现异常"""



class ServiceHealthCheckError(ServiceLocatorError):
    """服务健康检查异常"""


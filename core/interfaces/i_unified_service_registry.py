#!/usr/bin/env python3
"""
统一服务注册表接口定义

本模块定义了服务注册表分层架构的核心抽象接口, 为不同类型的服务注册表
提供统一的操作规范和生命周期管理.

设计原则:
1. 接口隔离: 不同层次的服务注册表实现不同的接口
2. 依赖倒置: 高层模块依赖抽象接口, 不依赖具体实现
3. 单一职责: 每个接口只负责特定层次的服务注册功能
4. 开闭原则: 对扩展开放, 对修改封闭

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Generic, TypeVar

# 泛型类型定义
T = TypeVar("T")


class ServiceLifecycleState(Enum):
    """服务生命周期状态枚举"""

    UNKNOWN = "unknown"
    INITIALIZING = "initializing"
    READY = "ready"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"
    DEGRADED = "degraded"


class ServiceType(Enum):
    """服务类型枚举"""

    DATA_SERVICE = "data_service"
    UI_SERVICE = "ui_service"
    STRATEGY_SERVICE = "strategy_service"
    BACKGROUND_SERVICE = "background_service"
    ADAPTER_SERVICE = "adapter_service"
    ORCHESTRATION_SERVICE = "orchestration_service"


@dataclass
class ServiceMetadata:
    """服务元数据"""

    service_id: str
    service_type: ServiceType
    name: str
    description: str | None = None
    version: str | None = None
    tags: list[str] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()
        if self.updated_at is None:
            self.updated_at = self.created_at


@dataclass
class ServiceRegistration(Generic[T]):
    """服务注册信息"""

    metadata: ServiceMetadata
    service_instance: T
    state: ServiceLifecycleState = ServiceLifecycleState.UNKNOWN
    health_check_url: str | None = None
    dependencies: list[str] | None = None
    properties: dict[str, Any] | None = None


class IUnifiedServiceRegistry(ABC, Generic[T]):
    """统一服务注册表抽象接口

    定义了服务注册表的核心操作规范, 支持泛型以适应不同类型的服务实例.
    所有具体的服务注册表实现都应该继承此接口.
    """

    @abstractmethod
    def register_service(self, registration: ServiceRegistration[T]) -> bool:
        """注册服务

        Args:
            registration: 服务注册信息

        Returns:
            bool: 注册是否成功

        Raises:
            ServiceRegistrationError: 服务注册失败时抛出
        """
        pass

    @abstractmethod
    def unregister_service(self, service_id: str) -> bool:
        """注销服务

        Args:
            service_id: 服务ID

        Returns:
            bool: 注销是否成功
        """
        pass

    @abstractmethod
    def get_service(self, service_id: str) -> ServiceRegistration[T] | None:
        """获取服务注册信息

        Args:
            service_id: 服务ID

        Returns:
            Optional[ServiceRegistration[T]]: 服务注册信息, 不存在时返回None
        """
        pass

    @abstractmethod
    def list_services(
        self, service_type: ServiceType | None = None
    ) -> list[ServiceRegistration[T]]:
        """列出所有服务

        Args:
            service_type: 可选的服务类型过滤条件

        Returns:
            List[ServiceRegistration[T]]: 服务注册信息列表
        """
        pass

    @abstractmethod
    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新服务状态

        Args:
            service_id: 服务ID
            state: 新的服务状态

        Returns:
            bool: 更新是否成功
        """
        pass

    @abstractmethod
    def health_check(self, service_id: str) -> bool:
        """服务健康检查

        Args:
            service_id: 服务ID

        Returns:
            bool: 服务是否健康
        """
        pass

    @abstractmethod
    def clear_all(self) -> bool:
        """清空所有服务注册信息

        Returns:
            bool: 清空是否成功
        """
        pass

    @abstractmethod
    def get_service_count(self) -> int:
        """获取已注册服务数量

        Returns:
            int: 服务数量
        """
        pass


class IServiceRegistryFacade(ABC):
    """服务注册表门面接口

    为应用层提供统一的服务注册表访问入口, 屏蔽底层实现细节.
    支持多种服务类型的统一管理和跨服务类型的操作.
    """

    @abstractmethod
    def register_data_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册数据服务"""
        pass

    @abstractmethod
    def register_ui_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册UI服务"""
        pass

    @abstractmethod
    def register_strategy_service(self, service_id: str, service_instance: Any, **kwargs) -> bool:
        """注册策略服务"""
        pass

    @abstractmethod
    def get_service_by_type(self, service_type: ServiceType, service_id: str) -> Any | None:
        """根据类型获取服务实例"""
        pass

    @abstractmethod
    def list_all_services(self) -> dict[ServiceType, list[ServiceRegistration]]:
        """列出所有类型的服务"""
        pass

    @abstractmethod
    def health_check_all(self) -> dict[str, bool]:
        """对所有服务进行健康检查"""
        pass

#!/usr/bin/env python3
"""
数据服务注册表接口
定义服务注册、发现、生命周期管理机制
支持服务的动态注册、注销、查找和健康检查
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from enum import Enum
from typing import Any

from share.types.data_types import DataType

from .i_data_orchestrator import IDataService


class ServiceLifecycleState(Enum):
    """服务生命周期状态"""

    REGISTERED = "registered"  # 已注册
    INITIALIZING = "initializing"  # 初始化中
    ACTIVE = "active"  # 活跃
    INACTIVE = "inactive"  # 非活跃
    ERROR = "error"  # 错误状态
    UNREGISTERED = "unregistered"  # 已注销


class ServiceRegistrationInfo:
    """服务注册信息"""

    def __init__(
        self,
        service_id: str,
        service_type: str,
        data_types: list[DataType],
        service_factory: type | Callable,
        config: dict[str, Any] | None = None,
        dependencies: list[str] | None = None,
        priority: int = 0,
    ):
        self.service_id = service_id
        self.service_type = service_type
        self.data_types = data_types
        self.service_factory = service_factory
        self.config = config or {}
        self.dependencies = dependencies or []
        self.priority = priority  # 优先级, 数字越大优先级越高
        self.state = ServiceLifecycleState.REGISTERED
        self.instance: IDataService | None = None
        self.error_message: str | None = None
        self.registration_time: float | None = None
        self.last_health_check: float | None = None


class IDataServiceRegistry(ABC):
    """数据服务注册表接口
    定义数据服务注册表的标准接口，用于统一管理数据服务的注册、发现和调用

    主要功能：
    - 服务注册与注销
    - 服务发现与查询
    - 服务健康检查
    - 服务版本管理
    """

    @abstractmethod
    def register_service(
        self,
        service_id: str,
        service_type: str,
        data_types: list[DataType],
        service_factory: type | Callable,
        config: dict[str, Any] | None = None,
        dependencies: list[str] | None = None,
        priority: int = 0,
    ) -> bool:
        """注册服务

        Args:
            service_id: 服务唯一标识
            service_type: 服务类型（如download、validation、gap_analysis等）
            data_types: 支持的数据类型列表
            service_factory: 服务工厂（类或工厂函数）
            config: 服务配置
            dependencies: 依赖的其他服务ID列表
            priority: 服务优先级
        Returns:
            是否注册成功
        """
        pass

    @abstractmethod
    def unregister_service(self, service_id: str) -> bool:
        """注销服务

        Args:
            service_id: 服务ID

        Returns:
            是否注销成功
        """
        pass

    @abstractmethod
    def get_service(
        self,
        service_type: str,
        data_type: DataType | None = None,
        service_id: str | None = None,
    ) -> IDataService | None:
        """获取服务实例

        Args:
            service_type: 服务类型
            data_type: 数据类型（可选, 用于筛选支持特定数据类型的服务）
            service_id: 特定服务ID（可选, 用于获取特定服务）
        Returns:
            服务实例, 如果未找到返回None
        """
        pass

    @abstractmethod
    def get_services(
        self, service_type: str, data_type: DataType | None = None
    ) -> list[IDataService]:
        """获取多个服务实例

        Args:
            service_type: 服务类型
            data_type: 数据类型（可选）

        Returns:
            服务实例列表, 按优先级排序
        """
        pass

    @abstractmethod
    def list_services(
        self,
        service_type: str | None = None,
        data_type: DataType | None = None,
        state: ServiceLifecycleState | None = None,
    ) -> list[ServiceRegistrationInfo]:
        """列出服务信息

        Args:
            service_type: 服务类型过滤（可选）
            data_type: 数据类型过滤（可选）
            state: 状态过滤（可选）

        Returns:
            服务注册信息列表
        """
        pass

    @abstractmethod
    def get_service_info(self, service_id: str) -> ServiceRegistrationInfo | None:
        """获取服务注册信息

        Args:
            service_id: 服务ID

        Returns:
            服务注册信息, 如果未找到返回None
        """
        pass

    @abstractmethod
    def check_service_health(self, service_id: str) -> bool:
        """检查服务健康状态
        Args:
            service_id: 服务ID

        Returns:
            服务是否健康
        """
        pass

    @abstractmethod
    def check_all_services_health(self) -> dict[str, bool]:
        """检查所有服务健康状态
        Returns:
            服务ID到健康状态的映射
        """
        pass

    @abstractmethod
    def get_supported_data_types(self) -> list[DataType]:
        """获取所有已注册服务支持的数据类型
        Returns:
            支持的数据类型列表
        """
        pass

    @abstractmethod
    def get_service_types(self) -> list[str]:
        """获取所有已注册的服务类型
        Returns:
            服务类型列表
        """
        pass

    @abstractmethod
    def initialize_services(self) -> dict[str, bool]:
        """初始化所有已注册的服务
        按依赖关系顺序初始化服务实例.

        Returns:
            服务ID到初始化结果的映射
        """
        pass

    @abstractmethod
    def shutdown_services(self) -> dict[str, bool]:
        """关闭所有服务
        按依赖关系逆序关闭服务实例.

        Returns:
            服务ID到关闭结果的映射
        """
        pass

    @abstractmethod
    def get_registry_status(self) -> dict[str, Any]:
        """获取注册表状态
        Returns:
            注册表状态信息
        """
        pass

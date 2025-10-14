#!/usr/bin/env python3
"""
服务适配器接口
定义服务适配器的核心接口，负责不同服务之间的适配和转换。
核心功能：1. 服务适配 - 适配不同服务的接口差异 2. 数据转换 - 转换不同服务的数据格式
3. 协议转换 - 转换不同服务的通信协议 4. 错误处理 - 处理服务间的错误转换
设计原则：- 支持多种服务类型 - 提供可配置的适配规则 - 集成到服务管理框架
- 确保适配过程的可靠性和效率"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class ServiceLifecycleState(Enum):
    """服务生命周期状态枚举"""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"
    UNKNOWN = "unknown"


class ServiceHealthStatus:
    """服务健康状态"""

    def __init__(
        self,
        is_healthy: bool,
        status: str,
        last_check_time: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        self.is_healthy = is_healthy
        self.status = status
        self.last_check_time = last_check_time
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "is_healthy": self.is_healthy,
            "status": self.status,
            "last_check_time": self.last_check_time,
            "details": self.details,
        }


class IServiceAdapter(ABC):
    """服务适配器接口

    定义服务适配器的标准接口，用于将遗留服务适配到新的服务治理框架中。
    """

    @abstractmethod
    def initialize(self) -> bool:
        """初始化适配器
        Returns:
            bool: 初始化是否成功
        """
        pass

    @abstractmethod
    def start(self) -> bool:
        """启动服务

        Returns:
            bool: 启动是否成功
        """
        pass

    @abstractmethod
    def stop(self) -> bool:
        """停止服务

        Returns:
            bool: 停止是否成功
        """
        pass

    @abstractmethod
    def restart(self) -> bool:
        """重启服务

        Returns:
            bool: 重启是否成功
        """
        pass

    @abstractmethod
    def get_health_status(self) -> ServiceHealthStatus:
        """获取服务健康状态
        Returns:
            ServiceHealthStatus: 服务健康状态
        """
        pass

    @abstractmethod
    def get_service_info(self) -> dict[str, Any]:
        """获取服务信息

        Returns:
            Dict[str, Any]: 服务信息字典
        """
        return {
            "service_name": self.service_name,
            "is_running": self.is_running,
            "health_status": self.get_health_status().to_dict(),
        }

    @abstractmethod
    def verify_service_adapter(self):
        """验证适配参数"""
        pass

    @abstractmethod
    def shutdown(self) -> None:
        """关闭适配器，清理资源"""
        pass

    @property
    @abstractmethod
    def service_name(self) -> str:
        """获取服务名称

        Returns:
            str: 服务名称
        """
        pass

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """检查服务是否正在运行
        Returns:
            bool: 服务是否正在运行
        """
        pass

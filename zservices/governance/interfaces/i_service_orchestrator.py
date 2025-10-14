#!/usr/bin/env python3
"""
服务编排器接口定义
定义服务编排器的标准接口, 用于服务生命周期管理、依赖关系处理和编排逻辑.
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class ServiceState(Enum):
    """服务状态"""

    STOPPED = "stopped"  # 已停止
    STARTING = "starting"  # 启动中
    RUNNING = "running"  # 运行中
    STOPPING = "stopping"  # 停止中
    FAILED = "failed"  # 失败
    UNKNOWN = "unknown"  # 未知状态


class IServiceOrchestrator(ABC):
    """服务编排器接口
    定义服务编排器的标准接口, 负责管理服务的生命周期、依赖关系和编排逻辑.
    """

    @abstractmethod
    def start(self) -> None:
        """启动编排器"""
        pass

    @abstractmethod
    def stop(self) -> None:
        """停止编排器"""
        pass

    @abstractmethod
    def register_service_dependency(
        self, service_name: str, depends_on: list[str], required: bool = True, timeout: int = 300
    ) -> None:
        """注册服务依赖关系

        Args:
            service_name: 服务名称
            depends_on: 依赖的服务列表
            required: 是否为必需依赖
            timeout: 依赖等待超时（秒）
        """
        pass

    @abstractmethod
    def start_service(
        self, service_name: str, wait_for_dependencies: bool = True, timeout: int | None = None
    ) -> str:
        """启动服务

        Args:
            service_name: 服务名称
            wait_for_dependencies: 是否等待依赖服务
            timeout: 超时时间（秒）
        Returns:
            任务ID
        """
        pass

    @abstractmethod
    def stop_service(
        self, service_name: str, force: bool = False, timeout: int | None = None
    ) -> str:
        """停止服务

        Args:
            service_name: 服务名称
            force: 是否强制停止
            timeout: 超时时间（秒）
        Returns:
            任务ID
        """
        pass

    @abstractmethod
    def restart_service(self, service_name: str, timeout: int | None = None) -> str:
        """重启服务

        Args:
            service_name: 服务名称
            timeout: 超时时间（秒）
        Returns:
            任务ID
        """
        pass

    @abstractmethod
    def start_all_services(self, timeout: int | None = None) -> list[str]:
        """启动所有服务
        Args:
            timeout: 超时时间（秒）
        Returns:
            任务ID列表
        """
        pass

    @abstractmethod
    def stop_all_services(self, timeout: int | None = None) -> list[str]:
        """停止所有服务
        Args:
            timeout: 超时时间（秒）
        Returns:
            任务ID列表
        """
        pass

    @abstractmethod
    def get_task_status(self, task_id: str) -> dict[str, Any] | None:
        """获取任务状态
        Args:
            task_id: 任务ID

        Returns:
            任务状态信息
        """
        pass

    @abstractmethod
    def get_orchestration_status(self) -> dict[str, Any]:
        """获取编排状态
        Returns:
            编排状态信息
        """
        pass

    @abstractmethod
    def get_service_state(self, service_name: str) -> ServiceState:
        """获取服务状态
        Args:
            service_name: 服务名称

        Returns:
            服务状态
        """
        pass

    @abstractmethod
    def list_pending_tasks(self) -> list[dict[str, Any]]:
        """列出待处理任务
        Returns:
            待处理任务列表
        """
        pass

    @abstractmethod
    def list_running_tasks(self) -> list[dict[str, Any]]:
        """列出运行中任务
        Returns:
            运行中任务列表
        """
        pass

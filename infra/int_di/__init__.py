"""
依赖注入接口模块

定义依赖容器、命令总线、服务适配器等核心接口,
提供统一的依赖注入抽象.
"""

from .i_command_bus import ICommandBus
from .i_dependency_container import IDependencyContainer
from .i_service_adapter import IServiceAdapter

__all__ = [
    "IDependencyContainer",
    "ICommandBus",
    "IServiceAdapter",
]

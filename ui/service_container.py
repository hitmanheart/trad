"""
服务容器模块
"""

from typing import Any, Dict, Type, TypeVar

T = TypeVar("T")


class ServiceContainer:
    """服务容器，用于管理全局服务实例"""

    def __init__(self):
        """初始化服务容器"""
        self._services: Dict[str, Any] = {}
        self._initializing: set = set()

    def register(self, name: str, service: Any) -> None:
        """注册服务实例"""
        self._services[name] = service

    def get(self, name: str, service_type: Type[T]) -> T:
        """获取服务实例"""
        if name not in self._services:
            raise KeyError(f"服务 '{name}' 未注册")
        return self._services[name]

    def has(self, name: str) -> bool:
        """检查服务是否已注册"""
        return name in self._services

    def clear(self) -> None:
        """清空所有服务"""
        self._services.clear()
        self._initializing.clear()


# 创建全局服务容器实例
service_container = ServiceContainer()

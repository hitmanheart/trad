"""
服务容器模块
提供统一的服务注册、发现和依赖注入机制
解决服务依赖混乱的问题
"""

import threading

from typing import Any, Dict, Optional, TypeVar

T = TypeVar("T")


class ServiceContainer:
    """服务容器类，用于统一管理所有系统服务"""

    _instance: Optional["ServiceContainer"] = None
    _lock = threading.RLock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._services: Dict[str, Any] = {}
                cls._instance._initializing: Dict[str, threading.Event] = {}
        return cls._instance

    def register(self, name: str, service: Any, overwrite: bool = False) -> None:
        """
        注册服务到容器

        Args:
            name: 服务名称
            service: 服务实例
            overwrite: 是否允许覆盖已存在的服务
        """
        with self._lock:
            if name in self._services and not overwrite:
                raise ValueError(f"服务 '{name}' 已存在，请使用不同名称或设置overwrite=True")
            self._services[name] = service
            # 如果服务正在初始化，设置事件为完成
            if name in self._initializing:
                self._initializing[name].set()

    def get(self, name: str, default: Any = None, wait: bool = False, timeout: float = 5.0) -> Any:
        """
        从容器获取服务

        Args:
            name: 服务名称
            default: 服务不存在时的默认值
            wait: 是否等待服务初始化完成
            timeout: 等待超时时间（秒）

        Returns:
            服务实例或默认值
        """
        with self._lock:
            # 检查服务是否已存在
            if name in self._services:
                return self._services[name]

            # 如果服务不存在但正在初始化且设置了等待，则等待服务初始化完成
            if wait and name in self._initializing:
                event = self._initializing[name]
                # 释放锁，等待服务初始化
                self._lock.release()
                success = event.wait(timeout=timeout)
                self._lock.acquire()

                # 重新检查服务是否已注册
                if success and name in self._services:
                    return self._services[name]

        return default

    def has(self, name: str) -> bool:
        """
        检查服务是否存在

        Args:
            name: 服务名称

        Returns:
            服务是否存在
        """
        return name in self._services

    def start_initialization(self, name: str) -> None:
        """
        标记服务开始初始化

        Args:
            name: 服务名称
        """
        with self._lock:
            if name not in self._initializing:
                self._initializing[name] = threading.Event()

    def complete_initialization(self, name: str, service: Any) -> None:
        """
        完成服务初始化并注册服务

        Args:
            name: 服务名称
            service: 服务实例
        """
        with self._lock:
            self._services[name] = service
            if name in self._initializing:
                self._initializing[name].set()
                # 清理初始化事件
                del self._initializing[name]

    def get_all_services(self) -> Dict[str, Any]:
        """
        获取所有已注册的服务

        Returns:
            所有服务的字典
        """
        return dict(self._services)

    def clear(self) -> None:
        """
        清除所有服务（主要用于测试）
        """
        with self._lock:
            self._services.clear()
            self._initializing.clear()


# 创建全局服务容器实例
service_container = ServiceContainer()

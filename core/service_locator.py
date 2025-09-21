#!/usr/bin/env python3
"""
服务定位器模式实现

用于解耦循环依赖，提供统一的服务获取接口。
避免直接导入具体实现类，通过服务定位器获取服务实例。

Author: AI Assistant
Date: 2024-12-19
"""

import threading
from typing import Any, Optional, TypeVar

T = TypeVar("T")


class ServiceLocator:
    """服务定位器

    单例模式实现，提供全局服务注册和获取功能。
    用于解耦循环依赖问题。
    """

    _instance: Optional["ServiceLocator"] = None
    _lock = threading.Lock()

    def __init__(self):
        if ServiceLocator._instance is not None:
            raise RuntimeError("ServiceLocator is a singleton. Use get_instance() instead.")
        self._services: dict[str, Any] = {}
        self._config = None

    @classmethod
    def get_instance(cls) -> "ServiceLocator":
        """获取单例实例"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def register_service(self, service_name: str, service_instance: Any) -> None:
        """注册服务

        Args:
            service_name: 服务名称
            service_instance: 服务实例
        """
        self._services[service_name] = service_instance

    def get_service(self, service_name: str) -> Any:
        """获取服务

        Args:
            service_name: 服务名称

        Returns:
            服务实例

        Raises:
            KeyError: 服务未注册
        """
        if service_name not in self._services:
            raise KeyError(f"Service '{service_name}' not registered")
        return self._services[service_name]

    def has_service(self, service_name: str) -> bool:
        """检查服务是否已注册

        Args:
            service_name: 服务名称

        Returns:
            是否已注册
        """
        return service_name in self._services

    def set_config(self, config: Any) -> None:
        """设置配置对象

        Args:
            config: 配置对象
        """
        self._config = config

    def get_config(self) -> Any:
        """获取配置对象

        Returns:
            配置对象

        Raises:
            RuntimeError: 配置未设置
        """
        if self._config is None:
            raise RuntimeError("Config not set in ServiceLocator")
        return self._config

    def clear(self) -> None:
        """清空所有服务（主要用于测试）"""
        self._services.clear()
        self._config = None

    @classmethod
    def reset(cls) -> None:
        """重置单例（主要用于测试）"""
        with cls._lock:
            cls._instance = None

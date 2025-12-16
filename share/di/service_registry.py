"""Share层服务注册表

从zinfra.registry.service_registry迁移的服务注册表，避免循环依赖。
遵循新五层架构设计，Share层提供零依赖的服务注册机制。

提供统一的服务注册和发现机制，支持:
1. 服务类型注册和实例管理
2. 依赖注入和生命周期管理
3. 循环依赖检测
4. 服务健康检查
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, TypeVar

from share.utils import generate_trace_id

T = TypeVar("T")


class CircularDependencyError(Exception):
    """循环依赖错误"""



class ServiceNotFoundError(Exception):
    """服务未找到错误"""



class ServiceRegistry:
    """服务注册表

    提供线程安全的服务注册和发现机制。
    支持单例模式、工厂模式和原型模式。
    """

    def __init__(self):
        self._services: dict[str, Any] = {}
        self._factories: dict[str, Callable[[], Any]] = {}
        self._singletons: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._dependency_stack: list[str] = []
        self.logger = logging.getLogger(__name__)
        self._registry_trace_id = generate_trace_id()

    def register_service(
        self,
        service_name: str,
        service_instance: Any,
        singleton: bool = True,
    ) -> None:
        """注册服务实例

        Args:
            service_name: 服务名称
            service_instance: 服务实例
            singleton: 是否为单例模式

        """
        with self._lock:
            if singleton:
                self._singletons[service_name] = service_instance
            else:
                self._services[service_name] = service_instance

            self.logger.info(
                f"服务注册成功: {service_name}",
                extra={
                    "trace_id": self._registry_trace_id,
                    "service_name": service_name,
                    "singleton": singleton,
                },
            )

    def register_factory(
        self,
        service_name: str,
        factory: Callable[[], Any],
        singleton: bool = True,
    ) -> None:
        """注册服务工厂

        Args:
            service_name: 服务名称
            factory: 服务工厂函数
            singleton: 是否为单例模式

        """
        with self._lock:
            self._factories[service_name] = factory

            self.logger.info(
                f"服务工厂注册成功: {service_name}",
                extra={
                    "trace_id": self._registry_trace_id,
                    "service_name": service_name,
                    "singleton": singleton,
                },
            )

    def get_service(self, service_name: str) -> Any:
        """获取服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例

        Raises:
            ServiceNotFoundError: 服务未找到
            CircularDependencyError: 循环依赖

        """
        with self._lock:
            # 检查循环依赖
            if service_name in self._dependency_stack:
                dependency_chain = " -> ".join(self._dependency_stack + [service_name])
                raise CircularDependencyError(
                    f"检测到循环依赖: {dependency_chain}",
                )

            # 检查单例缓存
            if service_name in self._singletons:
                return self._singletons[service_name]

            # 检查直接注册的服务
            if service_name in self._services:
                return self._services[service_name]

            # 使用工厂创建服务
            if service_name in self._factories:
                self._dependency_stack.append(service_name)
                try:
                    factory = self._factories[service_name]
                    instance = factory()

                    # 缓存单例
                    self._singletons[service_name] = instance

                    self.logger.debug(
                        f"服务实例创建成功: {service_name}",
                        extra={
                            "trace_id": self._registry_trace_id,
                            "service_name": service_name,
                        },
                    )

                    return instance
                finally:
                    self._dependency_stack.pop()

            raise ServiceNotFoundError(f"服务未找到: {service_name}")

    def has_service(self, service_name: str) -> bool:
        """检查服务是否已注册

        Args:
            service_name: 服务名称

        Returns:
            是否已注册

        """
        with self._lock:
            return (
                service_name in self._services
                or service_name in self._factories
                or service_name in self._singletons
            )

    def unregister_service(self, service_name: str) -> None:
        """注销服务

        Args:
            service_name: 服务名称

        """
        with self._lock:
            self._services.pop(service_name, None)
            self._factories.pop(service_name, None)
            self._singletons.pop(service_name, None)

            self.logger.info(
                f"服务注销成功: {service_name}",
                extra={
                    "trace_id": self._registry_trace_id,
                    "service_name": service_name,
                },
            )

    def clear_all(self) -> None:
        """清空所有服务注册"""
        with self._lock:
            self._services.clear()
            self._factories.clear()
            self._singletons.clear()
            self._dependency_stack.clear()

            self.logger.info(
                "所有服务已清空",
                extra={"trace_id": self._registry_trace_id},
            )

    def get_registered_services(self) -> list[str]:
        """获取所有已注册的服务名称

        Returns:
            服务名称列表

        """
        with self._lock:
            all_services = set()
            all_services.update(self._services.keys())
            all_services.update(self._factories.keys())
            all_services.update(self._singletons.keys())
            return list(all_services)

    def health_check(self) -> dict[str, Any]:
        """服务注册表健康检查

        Returns:
            健康检查结果

        """
        with self._lock:
            return {
                "registry_trace_id": self._registry_trace_id,
                "total_services": len(self.get_registered_services()),
                "direct_services": len(self._services),
                "factory_services": len(self._factories),
                "singleton_services": len(self._singletons),
                "dependency_stack_depth": len(self._dependency_stack),
            }


# 全局服务注册表实例
_global_registry: ServiceRegistry | None = None
_registry_lock = threading.Lock()


def get_global_registry() -> ServiceRegistry:
    """获取全局服务注册表实例

    Returns:
        全局服务注册表

    """
    global _global_registry
    if _global_registry is None:
        with _registry_lock:
            if _global_registry is None:
                _global_registry = ServiceRegistry()
                # 初始化核心服务
                _initialize_core_services(_global_registry)
    return _global_registry


def _initialize_core_services(registry: ServiceRegistry) -> None:
    """初始化核心服务"""
    try:
        from share.interfaces.i_audit_service import IAuditService
        from share.interfaces.i_logger import ILogger
        from zinfra.adapters.audit_service_adapter import AuditServiceAdapter
        from zinfra.adapters.logger_adapter import LoggerAdapter

        # 注册日志服务
        logger_instance = LoggerAdapter("global", "INFO")
        registry.register_service(ILogger, logger_instance, singleton=True)

        # 注册审计服务
        audit_instance = AuditServiceAdapter()
        registry.register_service(IAuditService, audit_instance, singleton=True)

    except ImportError as e:
        # 如果导入失败，记录错误但不阻止注册表创建
        import logging
        logging.getLogger(__name__).warning(f"Failed to initialize core services: {e}")


def reset_global_registry() -> None:
    """重置全局服务注册表（主要用于测试）"""
    global _global_registry
    with _registry_lock:
        if _global_registry is not None:
            _global_registry.clear_all()
        _global_registry = None

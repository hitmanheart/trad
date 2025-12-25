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

from share.interfaces.i_audit_service import AuditAction, IAuditService
from share.interfaces.i_logger import ILogger
from share.types import AuditLevel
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
        self._services: dict[Any, Any] = {}
        self._factories: dict[Any, Callable[[], Any]] = {}
        self._singletons: dict[Any, Any] = {}
        self._lock = threading.RLock()
        self._dependency_stack: list[Any] = []
        self.logger = logging.getLogger(__name__)
        self._registry_trace_id = generate_trace_id()

    def register_service(
        self,
        service_name: Any,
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
                f"服务注册成功: {service_name!s}",
                extra={
                    "trace_id": self._registry_trace_id,
                    "service_name": str(service_name),
                    "singleton": singleton,
                },
            )

    def register_factory(
        self,
        service_name: Any,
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
                f"服务工厂注册成功: {service_name!s}",
                extra={
                    "trace_id": self._registry_trace_id,
                    "service_name": str(service_name),
                    "singleton": singleton,
                },
            )

    def get_service(self, service_name: Any) -> Any:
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
                dependency_chain = " -> ".join(
                    [str(x) for x in (self._dependency_stack + [service_name])]
                )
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
                        f"服务实例创建成功: {service_name!s}",
                        extra={
                            "trace_id": self._registry_trace_id,
                            "service_name": str(service_name),
                        },
                    )

                    return instance
                finally:
                    self._dependency_stack.pop()

            raise ServiceNotFoundError(f"服务未找到: {service_name!s}")

    def has_service(self, service_name: Any) -> bool:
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

    def unregister_service(self, service_name: Any) -> None:
        """注销服务

        Args:
            service_name: 服务名称

        """
        with self._lock:
            self._services.pop(service_name, None)
            self._factories.pop(service_name, None)
            self._singletons.pop(service_name, None)

            self.logger.info(
                f"服务注销成功: {service_name!s}",
                extra={
                    "trace_id": self._registry_trace_id,
                    "service_name": str(service_name),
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
            return [str(x) for x in all_services]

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
                _initialize_core_services(_global_registry)
    return _global_registry


class _StdlibLogger(ILogger):
    def __init__(self, name: str = "global") -> None:
        self._logger = logging.getLogger(name)
        self._context: dict[str, Any] = {}

    def set_context(self, **kwargs: Any) -> None:
        self._context.update(kwargs)

    def clear_context(self) -> None:
        self._context.clear()

    def debug(self, message: str, **kwargs: Any) -> None:
        self._logger.debug(message, extra={**self._context, **kwargs})

    def info(self, message: str, **kwargs: Any) -> None:
        self._logger.info(message, extra={**self._context, **kwargs})

    def warning(self, message: str, **kwargs: Any) -> None:
        self._logger.warning(message, extra={**self._context, **kwargs})

    def error(self, message: str, exception: Exception | None = None, **kwargs: Any) -> None:
        if exception is not None:
            kwargs = {**kwargs, "exception": repr(exception)}
        self._logger.error(message, extra={**self._context, **kwargs})

    def critical(self, message: str, exception: Exception | None = None, **kwargs: Any) -> None:
        if exception is not None:
            kwargs = {**kwargs, "exception": repr(exception)}
        self._logger.critical(message, extra={**self._context, **kwargs})

    def log(self, level: str, message: str, **kwargs: Any) -> None:
        level_upper = level.upper()
        fn = getattr(self._logger, level_upper.lower(), None)
        if callable(fn):
            fn(message, extra={**self._context, **kwargs})
        else:
            self._logger.info(message, extra={**self._context, **kwargs})


class _StdlibAuditService(IAuditService):
    def __init__(self, logger: ILogger) -> None:
        self._logger = logger
        self._context: dict[str, Any] = {}

    def generate_trace_id(self) -> str:
        return generate_trace_id()

    # ---- Legacy compatibility (ServiceGovernanceBase expects these) ----
    def log(
        self,
        stage: str,
        event: str,
        data: dict[str, Any],
        trace_id: str | None = None,
        level: Any = None,
    ) -> str:
        trace = trace_id or self.generate_trace_id()
        payload = {
            "stage": stage,
            "event": event,
            "trace_id": trace,
            "level": getattr(level, "value", level),
        }
        payload.update(data or {})
        self._logger.info("audit_event", **payload)
        return trace

    def log_exception(
        self,
        stage: str,
        exception: Exception,
        operation: str,
        module: str,
        trace_id: str | None = None,
        additional_data: dict[str, Any] | None = None,
    ) -> str:
        trace = trace_id or self.generate_trace_id()
        payload = {
            "stage": stage,
            "operation": operation,
            "module": module,
            "trace_id": trace,
            "exception": repr(exception),
            **(additional_data or {}),
        }
        self._logger.error("audit_exception", **payload)
        return trace

    def log_audit(
        self,
        action: AuditAction,
        resource: str,
        level: AuditLevel = AuditLevel.MEDIUM,
        user_id: str | None = None,
        trace_id: str | None = None,
        **kwargs: Any,
    ) -> None:
        payload = {
            "action": getattr(action, "value", str(action)),
            "resource": resource,
            "level": getattr(level, "value", str(level)),
            "user_id": user_id,
            "trace_id": trace_id or self.generate_trace_id(),
            **kwargs,
        }
        self._logger.info("audit", **payload)

    def start_audit_session(self, session_id: str, user_id: str | None = None) -> str:
        trace_id = self.generate_trace_id()
        self._context = {"session_id": session_id, "user_id": user_id, "trace_id": trace_id}
        self._logger.info("audit_session_start", **self._context)
        return trace_id

    def end_audit_session(self, trace_id: str, status: str = "success") -> None:
        self._logger.info("audit_session_end", trace_id=trace_id, status=status, **self._context)
        self._context = {}

    def log_performance_audit(
        self,
        operation: str,
        duration_ms: float,
        trace_id: str | None = None,
        **kwargs: Any,
    ) -> None:
        self._logger.info(
            "performance_audit",
            operation=operation,
            duration_ms=duration_ms,
            trace_id=trace_id or self.generate_trace_id(),
            **kwargs,
        )

    def log_security_audit(
        self,
        event: str,
        level: AuditLevel,
        user_id: str | None = None,
        ip_address: str | None = None,
        trace_id: str | None = None,
        **kwargs: Any,
    ) -> None:
        self._logger.warning(
            "security_audit",
            event=event,
            level=getattr(level, "value", str(level)),
            user_id=user_id,
            ip_address=ip_address,
            trace_id=trace_id or self.generate_trace_id(),
            **kwargs,
        )

    def get_audit_context(self) -> dict[str, Any]:
        return dict(self._context)

    def set_audit_context(self, **kwargs: Any) -> None:
        self._context.update(kwargs)

    def clear_audit_context(self) -> None:
        self._context.clear()


def _build_core_logger() -> ILogger:
    return _StdlibLogger("global")


def _build_core_audit_service(logger: ILogger) -> IAuditService:
    return _StdlibAuditService(logger)


def _initialize_core_services(registry: ServiceRegistry) -> None:
    """初始化核心服务（Share-only）。

    目标：
    - 保证核心链路在 import 阶段可获取 ILogger/IAuditService；
    - 不引入 zinfra/zcore/zservices 等上层依赖，避免破坏训练域边界与分层契约。
    """

    logger_instance = _build_core_logger()
    registry.register_service(ILogger, logger_instance, singleton=True)
    registry.register_service(
        IAuditService, _build_core_audit_service(logger_instance), singleton=True
    )


def reset_global_registry() -> None:
    """重置全局服务注册表（主要用于测试）"""
    global _global_registry
    with _registry_lock:
        if _global_registry is not None:
            _global_registry.clear_all()
        _global_registry = None

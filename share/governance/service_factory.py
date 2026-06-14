"""Service Factory

服务工厂与注册表（Share 层契约实现）。
"""

import logging
from datetime import datetime
from threading import Lock
from typing import Any, TypeVar

from share.interfaces import IUnifiedServiceFactory

# 从统一类型包导入枚举
from share.types import ServiceHealthStatus
from share.utils import generate_trace_id

SERVICE_HEALTH_CHECK_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

TService = TypeVar("TService", bound="ServiceGovernanceBase")


class ServiceGovernanceBase:
    """服务治理基类

    所有服务都应该继承此基类，以获得统一的治理能力。
    """

    def __init__(self, service_name: str, config_manager: Any | None = None) -> None:
        self.service_name = service_name
        # 如果没有传入 config_manager，则创建默认的 UnifiedConfigManager
        if config_manager is None:
            from config.unified_config_v2 import config_manager as default_config_manager

            self.config_manager = default_config_manager
        else:
            self.config_manager = config_manager
        self.logger = logging.getLogger(f"Service.{service_name}")
        self._service_start_time = datetime.now()
        self._init_trace_id = generate_trace_id()
        self._health_status = ServiceHealthStatus.UNKNOWN

    @property
    def health_status(self) -> ServiceHealthStatus:
        return self._health_status

    @property
    def start_time(self) -> datetime:
        return self._service_start_time

    def get_health_status(self) -> ServiceHealthStatus:
        """获取服务健康状态"""
        return self._health_status

    def set_health_status(self, status: ServiceHealthStatus) -> None:
        """设置服务健康状态"""
        self._health_status = status
        self.logger.info(
            "服务健康状态更新: %s -> %s",
            self.service_name,
            status,
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.service_name,
                "health_status": status,
            },
        )

    def get_service_info(self) -> dict[str, Any]:
        """获取服务信息（Share 层契约）。"""
        return {
            "service_name": self.service_name,
            "health_status": self._health_status,
            "start_time": self._service_start_time,
        }

    def health_check(self) -> dict[str, Any]:
        """健康检查"""
        return {
            "service_name": self.service_name,
            "health_status": self._health_status,
            "start_time": self._service_start_time.isoformat(),
            "trace_id": self._init_trace_id,
        }

    def start(self) -> None:
        """启动服务"""
        self.set_health_status(ServiceHealthStatus.HEALTHY)
        self.logger.info(
            "服务启动: %s",
            self.service_name,
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.service_name,
            },
        )

    def stop(self) -> None:
        """停止服务"""
        self.set_health_status(ServiceHealthStatus.UNHEALTHY)
        self.logger.info(
            "服务停止: %s",
            self.service_name,
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.service_name,
            },
        )


class ServiceRegistry:
    """服务注册表"""

    def __init__(self) -> None:
        self._services: dict[str, ServiceGovernanceBase] = {}
        self._service_configs: dict[str, dict[str, Any]] = {}
        self._lock = Lock()
        self.logger = logging.getLogger("ServiceRegistry")

    def register_service(
        self,
        service_name: str,
        service: ServiceGovernanceBase,
        config: dict[str, Any] | None = None,
    ) -> None:
        """注册服务实例

        Args:
            service_name: 注册名（外部可见的服务键）
            service: 服务实例
            config: 服务配置

        """
        with self._lock:
            self._services[service_name] = service
            if config:
                self._service_configs[service_name] = config

            self.logger.info(
                "服务注册成功: %s",
                service_name,
                extra={
                    "service_name": service_name,
                    "trace_id": generate_trace_id(),
                },
            )

    def get_service(self, service_name: str) -> ServiceGovernanceBase:
        """获取服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None

        """
        with self._lock:
            if service_name not in self._services:
                raise KeyError(f"Service '{service_name}' not found")
            return self._services[service_name]

    def list_services(self) -> list[str]:
        """列出所有已注册服务名。"""
        with self._lock:
            return list(self._services.keys())

    def get_service_info(self, service_name: str) -> dict[str, Any]:
        """获取指定服务的信息。"""
        service = self.get_service(service_name)
        return service.get_service_info()

    def health_check(self, service_name: str) -> ServiceHealthStatus:
        """获取指定服务健康状态。"""
        service = self.get_service(service_name)
        return service.get_health_status()

    def get_all_services(self) -> dict[str, ServiceGovernanceBase]:
        """获取所有服务实例"""
        with self._lock:
            return self._services.copy()

    def unregister_service(self, service_name: str) -> None:
        """注销服务

        Args:
            service_name: 服务名称

        """
        with self._lock:
            if service_name not in self._services:
                raise KeyError(f"Service '{service_name}' not found")

            service = self._services.pop(service_name)
            self._service_configs.pop(service_name, None)
            service.stop()

            self.logger.info(
                "服务注销成功: %s",
                service_name,
                extra={
                    "service_name": service_name,
                    "trace_id": generate_trace_id(),
                },
            )

    def health_check_all(self) -> dict[str, dict[str, Any]]:
        """检查所有服务健康状态"""
        with self._lock:
            health_results = {}
            for service_name, service in self._services.items():
                try:
                    health_results[service_name] = service.health_check()
                except SERVICE_HEALTH_CHECK_RECOVERABLE_EXCEPTIONS as e:
                    health_results[service_name] = {
                        "service_name": service_name,
                        "health_status": ServiceHealthStatus.UNHEALTHY,
                        "error": str(e),
                        "trace_id": generate_trace_id(),
                    }
            return health_results


class ServiceGovernanceFactory(IUnifiedServiceFactory):
    """服务治理工厂

    提供统一的服务创建、注册和管理机制。
    """

    def __init__(self, config_manager: Any | None = None) -> None:
        self.config_manager = config_manager
        self.registry = ServiceRegistry()
        self.logger = logging.getLogger("ServiceGovernanceFactory")
        self._factory_trace_id = generate_trace_id()

    def create_service(
        self,
        service_type,
        service_name: str | None = None,
        config: dict[str, Any] | None = None,
        **kwargs,
    ) -> ServiceGovernanceBase:
        """创建服务实例

        Args:
            service_type: 服务类型（支持传入服务类）
            service_name: 服务名称
            config: 服务配置
            **kwargs: 额外参数

        Returns:
            服务实例

        Raises:
            ValueError: 不支持的服务类型

        """
        if service_name is None:
            service_name = f"service_{generate_trace_id()[:8]}"

        # 支持传入服务类（Share 层契约）
        if isinstance(service_type, type) and issubclass(service_type, ServiceGovernanceBase):
            service = service_type(service_name, **kwargs)
        else:
            # 兼容：允许传入字符串 service_type
            service = ServiceGovernanceBase(service_name, self.config_manager)

        # 注册服务（以 service_name 作为注册键）
        self.registry.register_service(service_name, service, config)

        self.logger.info(
            "服务创建成功: %s -> %s",
            service_type,
            service_name,
            extra={
                "trace_id": self._factory_trace_id,
                "service_type": service_type,
                "service_name": service_name,
            },
        )

        return service

    def get_service(self, service_name: str) -> ServiceGovernanceBase | None:
        """获取服务实例"""
        try:
            return self.registry.get_service(service_name)
        except KeyError:
            return None

    def register_service(
        self,
        service_name: str,
        service: ServiceGovernanceBase,
        config: dict[str, Any] | None = None,
    ) -> None:
        """通过工厂注册服务（契约方法）。"""
        self.registry.register_service(service_name, service, config)

    def get_registry(self) -> ServiceRegistry:
        """获取注册表（契约方法）。"""
        return self.registry

    def get_service_instance(
        self,
        service_class: type[TService],
        service_name: str,
        service_config: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> TService:
        """获取服务实例；不存在时按统一工厂契约创建并注册。"""
        existing = self.get_service(service_name)
        if isinstance(existing, service_class):
            return existing

        service = self.create_service(service_class, service_name, service_config, **kwargs)
        if not isinstance(service, service_class):
            raise TypeError(f"Created service does not match {service_class!r}: {service!r}")
        return service

    def list_services(self) -> list[str]:
        """列出已注册服务名称（统一工厂契约方法）。"""
        return self.registry.list_services()

    def health_check_all(self) -> dict[str, dict[str, Any]]:
        """检查所有服务健康状态（契约方法）。"""
        return self.registry.health_check_all()

    def get_all_services(self) -> dict[str, ServiceGovernanceBase]:
        """获取所有服务实例"""
        return self.registry.get_all_services()

    def health_check(self) -> dict[str, Any]:
        """工厂健康检查"""
        return {
            "factory_trace_id": self._factory_trace_id,
            "total_services": len(self.registry.get_all_services()),
            "services_health": self.registry.health_check_all(),
        }

    def shutdown_all(self) -> None:
        """关闭所有服务"""
        services = self.registry.get_all_services()
        for service_name in services:
            self.registry.unregister_service(service_name)

        self.logger.info(
            "所有服务已关闭",
            extra={"trace_id": self._factory_trace_id},
        )


# 全局服务治理工厂实例
_global_factory: ServiceGovernanceFactory | None = None
_factory_lock = Lock()


def get_global_factory() -> ServiceGovernanceFactory:
    """获取全局服务治理工厂实例"""
    global _global_factory
    if _global_factory is None:
        with _factory_lock:
            if _global_factory is None:
                _global_factory = ServiceGovernanceFactory()
    return _global_factory


def reset_global_factory() -> None:
    """重置全局服务治理工厂（主要用于测试）"""
    global _global_factory
    with _factory_lock:
        if _global_factory is not None:
            _global_factory.shutdown_all()
        _global_factory = None

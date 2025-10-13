"""Share层服务治理工厂

从zservices.governance.service_factory迁移的服务治理工厂，避免循环依赖。
遵循新五层架构设计，Share层提供零依赖的服务治理机制。

提供统一的服务创建、注册和管理机制, 确保所有服务都遵循标准化的治理规范.

核心功能:
1. 服务实例创建和管理
2. 服务注册和发现
3. 服务健康状态监控
4. 服务生命周期管理
5. 配置统一分发
"""

import logging
from datetime import datetime
from enum import Enum
from threading import Lock
from typing import Any

from share.interfaces import IUnifiedServiceFactory
from share.utils import generate_trace_id


class ServiceHealthStatus(Enum):
    """服务健康状态枚举"""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


class ServiceGovernanceBase:
    """服务治理基类
    
    所有服务都应该继承此基类，以获得统一的治理能力。
    """

    def __init__(self, service_name: str, config_manager=None):
        self.service_name = service_name
        # 如果没有传入 config_manager，则创建默认的 UnifiedConfigManager
        if config_manager is None:
            from config.unified_config_v2 import UnifiedConfigManagerV2
            self.config_manager = UnifiedConfigManagerV2()
        else:
            self.config_manager = config_manager
        self.logger = logging.getLogger(f"Service.{service_name}")
        self._service_start_time = datetime.now()
        self._init_trace_id = generate_trace_id()
        self._health_status = ServiceHealthStatus.UNKNOWN

    def get_health_status(self) -> str:
        """获取服务健康状态"""
        return self._health_status

    def set_health_status(self, status: str) -> None:
        """设置服务健康状态"""
        self._health_status = status
        self.logger.info(
            f"服务健康状态更新: {self.service_name} -> {status}",
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.service_name,
                "health_status": status,
            },
        )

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
            f"服务启动: {self.service_name}",
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.service_name,
            },
        )

    def stop(self) -> None:
        """停止服务"""
        self.set_health_status(ServiceHealthStatus.UNHEALTHY)
        self.logger.info(
            f"服务停止: {self.service_name}",
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.service_name,
            },
        )


class ServiceRegistry:
    """服务注册表"""

    def __init__(self):
        self._services: dict[str, ServiceGovernanceBase] = {}
        self._service_configs: dict[str, dict[str, Any]] = {}
        self._lock = Lock()
        self.logger = logging.getLogger("ServiceRegistry")

    def register_service(
        self, service: ServiceGovernanceBase, config: dict[str, Any] | None = None,
    ):
        """注册服务实例

        Args:
            service: 服务实例
            config: 服务配置

        """
        with self._lock:
            service_name = service.service_name
            self._services[service_name] = service
            if config:
                self._service_configs[service_name] = config

            self.logger.info(
                f"服务注册成功: {service_name}",
                extra={
                    "service_name": service_name,
                    "trace_id": generate_trace_id(),
                },
            )

    def get_service(self, service_name: str) -> ServiceGovernanceBase | None:
        """获取服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None

        """
        with self._lock:
            return self._services.get(service_name)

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
            if service_name in self._services:
                service = self._services.pop(service_name)
                self._service_configs.pop(service_name, None)
                service.stop()

                self.logger.info(
                    f"服务注销成功: {service_name}",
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
                except Exception as e:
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

    def __init__(self, config_manager=None):
        self.config_manager = config_manager
        self.registry = ServiceRegistry()
        self.logger = logging.getLogger("ServiceGovernanceFactory")
        self._factory_trace_id = generate_trace_id()

    def create_service(
        self,
        service_type: str,
        service_name: str | None = None,
        config: dict[str, Any] | None = None,
        **kwargs,
    ) -> ServiceGovernanceBase:
        """创建服务实例

        Args:
            service_type: 服务类型
            service_name: 服务名称
            config: 服务配置
            **kwargs: 额外参数

        Returns:
            服务实例

        Raises:
            ValueError: 不支持的服务类型

        """
        if service_name is None:
            service_name = f"{service_type}_{generate_trace_id()[:8]}"

        # 创建基础服务实例
        service = ServiceGovernanceBase(service_name, self.config_manager)

        # 注册服务
        self.registry.register_service(service, config)

        self.logger.info(
            f"服务创建成功: {service_type} -> {service_name}",
            extra={
                "trace_id": self._factory_trace_id,
                "service_type": service_type,
                "service_name": service_name,
            },
        )

        return service

    def get_service(self, service_name: str) -> ServiceGovernanceBase | None:
        """获取服务实例"""
        return self.registry.get_service(service_name)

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

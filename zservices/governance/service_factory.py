#!/usr/bin/env python3
"""服务治理工厂

提供统一的服务创建、注册和管理机制, 确保所有服务都遵循标准化的治理规范.

核心功能:
1. 服务实例创建和管理
2. 服务注册和发现
3. 服务健康状态监控
4. 服务生命周期管理
5. 配置统一分发
"""

from collections.abc import Callable, Mapping
from datetime import datetime
from threading import Lock, RLock
from typing import Protocol, TypedDict, TypeVar, cast

from config.unified_config_v2 import config_manager as unified_config_manager
from share.types import ServiceHealthStatus
from zcore.rules.governance.service_base import (
    JsonDict,
    ServiceGovernanceBase,
    _AuditServiceLike,
)
from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.logging import get_logger
from zservices.governance.adapters.data_operation_service_adapter import DataOperationServiceAdapter
from zservices.governance.adapters.data_orchestrator_adapter import DataOrchestratorAdapter
from zservices.governance.adapters.unified_data_downloader_adapter import (
    UnifiedDataDownloaderAdapter,
)

TService = TypeVar("TService", bound=ServiceGovernanceBase)
SERVICE_GOVERNANCE_FACTORY_KEY = "zservices.governance.service_factory.ServiceGovernanceFactory"
_SERVICE_FACTORY_LOCK = RLock()
_configured_service_factory: "ServiceGovernanceFactory | None" = None
SERVICE_FACTORY_GOVERNANCE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class _ConfigManagerLike(Protocol):
    def get_config(self, key: str, default: object | None = None) -> object:
        """Return config mapping for a service key."""


class ServiceHealthSummary(TypedDict):
    total_services: int
    healthy_count: int
    degraded_count: int
    unhealthy_count: int
    unknown_count: int
    services: dict[str, JsonDict]


class ServiceRegistry:
    """服务注册器"""

    def __init__(self) -> None:
        self._services: dict[str, ServiceGovernanceBase] = {}
        self._service_configs: dict[str, JsonDict] = {}
        self._lock = Lock()
        self.logger = get_logger("ServiceRegistry")

    def register_service(
        self,
        service: ServiceGovernanceBase,
        config: Mapping[str, object] | None = None,
    ) -> None:
        """注册服务实例

        Args:
            service: 服务实例
            config: 服务配置

        """
        with self._lock:
            service_name = service.service_name

            if service_name in self._services:
                self.logger.warning("服务 %s 已存在, 将被替换", service_name)

            self._services[service_name] = service
            if config:
                self._service_configs[service_name] = dict(config)

            self.logger.info("服务 %s 注册成功", service_name)

            # 审计服务注册
            audit_logger.info(
                stage="service_registry",
                event="service_registered",
                data={
                    "service_name": service_name,
                    "service_type": type(service).__name__,
                    "registration_time": datetime.now().isoformat(),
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

    def list_services(self) -> list[str]:
        """获取所有已注册服务的名称列表
        Returns:
            服务名称列表
        """
        with self._lock:
            return list(self._services.keys())

    def unregister_service(self, service_name: str) -> bool:
        """注销服务

        Args:
            service_name: 服务名称

        Returns:
            是否注销成功

        """
        with self._lock:
            if service_name in self._services:
                del self._services[service_name]
                self.logger.info("服务 %s 注销成功", service_name)
                return True
            self.logger.warning("尝试注销不存在的服务: %s", service_name)
            return False

    def get_service_health_summary(self) -> ServiceHealthSummary:
        """获取所有服务的健康状态摘要
        Returns:
            健康状态摘要
        """
        with self._lock:
            summary: ServiceHealthSummary = {
                "total_services": len(self._services),
                "healthy_count": 0,
                "degraded_count": 0,
                "unhealthy_count": 0,
                "unknown_count": 0,
                "services": {},
            }

            for name, service in self._services.items():
                try:
                    health_info = service.check_health()
                    status = health_info.get("status", ServiceHealthStatus.UNKNOWN)

                    summary["services"][name] = {
                        "status": status,
                        "last_check": health_info.get("check_time", "unknown"),
                    }

                    # 统计计数
                    if status == ServiceHealthStatus.HEALTHY:
                        summary["healthy_count"] += 1
                    elif status == ServiceHealthStatus.DEGRADED:
                        summary["degraded_count"] += 1
                    elif status == ServiceHealthStatus.UNHEALTHY:
                        summary["unhealthy_count"] += 1
                    else:
                        summary["unknown_count"] += 1

                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                    summary["services"][name] = {
                        "status": ServiceHealthStatus.UNHEALTHY,
                        "error": str(e),
                    }
                    summary["unhealthy_count"] += 1

            return summary

    def shutdown_all_services(self) -> None:
        """关闭所有已注册的服务"""
        with self._lock:
            for name, service in self._services.items():
                try:
                    self.logger.info("正在关闭服务: %s", name)
                    service.shutdown()
                except SERVICE_FACTORY_GOVERNANCE_EXCEPTIONS as e:
                    self.logger.error("关闭服务 %s 失败: %s", name, e)

            # 清空注册表
            self._services.clear()
            self._service_configs.clear()

            self.logger.info("所有服务已关闭")


class ServiceGovernanceFactory:
    """服务治理工厂

    负责创建、配置和管理符合治理标准的服务实例
    """

    def __init__(
        self,
        config_manager: _ConfigManagerLike | None = None,
        *,
        audit_service: _AuditServiceLike | None = None,
        data_operation_service_provider: Callable[[], object] | None = None,
    ) -> None:
        self.config_manager = config_manager or unified_config_manager
        self._audit_service = audit_service
        self._data_operation_service_provider = data_operation_service_provider
        self.registry = ServiceRegistry()
        self.logger = get_logger("ServiceGovernanceFactory")
        self._factory_trace_id = generate_trace_id()

        # 审计工厂初始化
        audit_logger.info(
            stage="service_factory",
            event="factory_initialized",
            data={
                "initialization_time": datetime.now().isoformat(),
                "config_manager_type": type(self.config_manager).__name__,
            },
        )

    def create_service(
        self,
        service_class: type[TService],
        service_name: str,
        service_config: Mapping[str, object] | None = None,
        auto_register: bool = True,
        **kwargs: object,
    ) -> TService:
        """创建服务实例

        Args:
            service_class: 服务类
            service_name: 服务名称
            service_config: 服务专用配置
            auto_register: 是否自动注册到服务注册表
            **kwargs: 服务构造参数
        Returns:
            服务实例

        """
        try:
            # 合并配置
            merged_config = self._merge_service_config(service_name, service_config)
            service_constructor = cast(Callable[..., TService], service_class)

            # 创建服务实例
            if "audit_service" in kwargs:
                service = service_constructor(
                    service_name=service_name,
                    config_manager=self.config_manager,
                    **kwargs,
                )
            else:
                service = service_constructor(
                    service_name=service_name,
                    config_manager=self.config_manager,
                    audit_service=self._audit_service,
                    **kwargs,
                )

            # 自动注册
            if auto_register:
                self.registry.register_service(service, merged_config)

            # 审计服务创建
            audit_logger.info(
                stage="service_factory",
                event="service_created",
                data={
                    "service_name": service_name,
                    "service_class": service_class.__name__,
                    "auto_registered": auto_register,
                    "creation_time": datetime.now().isoformat(),
                },
            )

            self.logger.info("服务 %s 创建成功", service_name)
            return service

        except SERVICE_FACTORY_GOVERNANCE_EXCEPTIONS as e:
            # 审计创建失败
            audit_logger.audit_exception(
                exception=e,
                stage="service_factory",
                context={
                    "operation": "create_service",
                    "module": "ServiceGovernanceFactory",
                    "service_name": service_name,
                    "service_class": service_class.__name__,
                },
            )

            self.logger.error("创建服务 %s 失败: %s", service_name, e)
            raise

    def register_service(
        self,
        service: ServiceGovernanceBase,
        config: Mapping[str, object] | None = None,
    ) -> None:
        """注册服务实例到工厂注册表

        Args:
            service: 服务实例
            config: 服务配置

        """
        self.registry.register_service(service, config)

    def unregister_service(self, service_name: str) -> bool:
        """注销服务

        Args:
            service_name: 服务名称

        Returns:
            是否注销成功

        """
        return self.registry.unregister_service(service_name)

    def _merge_service_config(
        self,
        service_name: str,
        service_config: Mapping[str, object] | None,
    ) -> JsonDict:
        """合并服务配置

        Args:
            service_name: 服务名称
            service_config: 服务专用配置

        Returns:
            合并后的配置

        """
        # 从全局配置获取服务配置
        raw_global_service_config = self.config_manager.get_config(f"services.{service_name}", {})

        # 合并配置（服务专用配置优先）
        merged_config: JsonDict = {}
        global_service_config = (
            dict(raw_global_service_config) if isinstance(raw_global_service_config, dict) else {}
        )
        merged_config.update(global_service_config)

        if service_config:
            merged_config.update(service_config)

        return merged_config

    def get_service(self, service_name: str) -> ServiceGovernanceBase | None:
        """获取已注册的服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None

        """
        return self.registry.get_service(service_name)

    def get_service_instance(
        self,
        service_class: type[TService],
        service_name: str,
        service_config: Mapping[str, object] | None = None,
        **kwargs: object,
    ) -> TService:
        """获取或创建服务实例，满足 IUnifiedServiceFactory 契约。"""
        existing = self.get_service(service_name)
        if existing is not None and isinstance(existing, service_class):
            return existing
        return self.create_service(
            service_class=service_class,
            service_name=service_name,
            service_config=service_config,
            auto_register=True,
            **kwargs,
        )

    def list_services(self) -> list[str]:
        """列出所有已注册的服务
        Returns:
            服务名称列表
        """
        return self.registry.list_services()

    def get_health_summary(self) -> ServiceHealthSummary:
        """获取所有服务的健康状态摘要
        Returns:
            健康状态摘要
        """
        return self.registry.get_service_health_summary()

    def perform_health_checks(self) -> ServiceHealthSummary:
        """对所有服务执行健康检查
        Returns:
            健康检查结果
        """
        trace_id = generate_trace_id()

        try:
            health_summary = self.get_health_summary()

            # 审计健康检查
            audit_logger.info(
                stage="service_factory",
                event="health_checks_completed",
                data={
                    "total_services": health_summary["total_services"],
                    "healthy_count": health_summary["healthy_count"],
                    "unhealthy_count": health_summary["unhealthy_count"],
                    "check_time": datetime.now().isoformat(),
                },
                trace_id=trace_id,
            )

            return health_summary

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            audit_logger.audit_exception(
                exception=e,
                stage="service_factory",
                trace_id=trace_id,
                context={
                    "operation": "perform_health_checks",
                    "module": "ServiceGovernanceFactory",
                },
            )
            raise

    def create_unified_data_downloader_adapter(
        self,
        service_name: str = "unified_data_downloader",
        service_config: Mapping[str, object] | None = None,
        auto_register: bool = True,
    ) -> UnifiedDataDownloaderAdapter:
        """创建统一数据下载器适配器
        Args:
            service_name: 服务名称
            service_config: 服务配置
            auto_register: 是否自动注册

        Returns:
            统一数据下载器适配器实例

        """
        return self.create_service(
            service_class=UnifiedDataDownloaderAdapter,
            service_name=service_name,
            service_config=service_config,
            auto_register=auto_register,
        )

    def create_data_operation_service_adapter(
        self,
        service_name: str = "data_operation_service",
        service_config: Mapping[str, object] | None = None,
        auto_register: bool = True,
    ) -> DataOperationServiceAdapter:
        """创建数据操作服务适配器
        Args:
            service_name: 服务名称
            service_config: 服务配置
            auto_register: 是否自动注册

        Returns:
            数据操作服务适配器实例

        """
        if self._data_operation_service_provider is None:
            raise RuntimeError(
                "DataOperationServiceAdapter 必须由组合根配置 IDataOperationService provider"
            )

        return self.create_service(
            service_class=DataOperationServiceAdapter,
            service_name=service_name,
            service_config=service_config,
            auto_register=auto_register,
            service_provider=self._data_operation_service_provider,
        )

    def create_data_orchestrator_adapter(
        self,
        service_name: str = "data_orchestrator",
        service_config: Mapping[str, object] | None = None,
        auto_register: bool = True,
    ) -> DataOrchestratorAdapter:
        """创建数据编排器适配器
        Args:
            service_name: 服务名称
            service_config: 服务配置
            auto_register: 是否自动注册

        Returns:
            数据编排器适配器实例

        """
        return self.create_service(
            service_class=DataOrchestratorAdapter,
            service_name=service_name,
            service_config=service_config,
            auto_register=auto_register,
        )

    def shutdown(self) -> None:
        """关闭工厂和所有服务"""
        try:
            self.logger.info("正在关闭服务治理工厂...")

            # 关闭所有服务
            self.registry.shutdown_all_services()

            # 审计工厂关闭
            audit_logger.info(
                stage="service_factory",
                event="factory_shutdown",
                data={"shutdown_time": datetime.now().isoformat()},
            )

            self.logger.info("服务治理工厂已关闭")

        except SERVICE_FACTORY_GOVERNANCE_EXCEPTIONS as e:
            audit_logger.audit_exception(
                exception=e,
                stage="service_factory",
                context={
                    "operation": "factory_shutdown",
                    "module": "ServiceGovernanceFactory",
                },
            )
            raise


def configure_service_factory(service_factory: ServiceGovernanceFactory) -> None:
    """由组合根配置 Container 所有的治理 factory compatibility facade。"""
    global _configured_service_factory

    with _SERVICE_FACTORY_LOCK:
        _configured_service_factory = service_factory


def resolve_service_factory(
    service_factory: ServiceGovernanceFactory | None = None,
    *,
    owner: object | None = None,
) -> ServiceGovernanceFactory:
    """返回显式或组合根配置的治理 factory，不访问 Container。"""
    if service_factory is not None:
        return service_factory

    if owner is not None:
        for attr_name in ("service_factory", "_service_factory"):
            candidate = getattr(owner, attr_name, None)
            if isinstance(candidate, ServiceGovernanceFactory):
                return candidate

    with _SERVICE_FACTORY_LOCK:
        if _configured_service_factory is not None:
            return _configured_service_factory
    raise RuntimeError(
        "ServiceGovernanceFactory 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


def get_service_factory() -> ServiceGovernanceFactory:
    """获取兼容服务工厂实例

    Returns:
        主 DI 容器解析出的服务工厂实例

    """
    return resolve_service_factory()


def reset_service_factory() -> None:
    """重置 compatibility facade，仅供测试隔离。"""
    global _configured_service_factory

    with _SERVICE_FACTORY_LOCK:
        if _configured_service_factory is not None:
            _configured_service_factory.shutdown()
        _configured_service_factory = ServiceGovernanceFactory()

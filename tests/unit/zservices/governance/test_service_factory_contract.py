"""
文件路径：tests/unit/zservices/governance/test_service_factory_contract.py
文件名：test_service_factory_contract.py
文件职责：验证服务治理工厂的注册、关闭与配置管理器类型契约。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

from zcore.rules.governance.service_base import ServiceGovernanceBase
from zservices.governance.service_factory import (
    ServiceGovernanceFactory,
    ServiceRegistry,
    _ConfigManagerLike,
    get_service_factory,
    reset_service_factory,
    resolve_service_factory,
)


class _AuditService:
    def generate_trace_id(self) -> str:
        return "factory-trace-id"

    def log(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object],
        trace_id: str | None = None,
        level: object | None = None,
    ) -> str:
        _ = stage, event, data, level
        return trace_id or self.generate_trace_id()

    def log_exception(
        self,
        stage: str,
        exception: Exception,
        operation: str,
        module: str,
        trace_id: str | None = None,
        additional_data: Mapping[str, object] | None = None,
    ) -> str:
        _ = stage, exception, operation, module, additional_data
        return trace_id or self.generate_trace_id()


class _ConfigManager:
    def get_config(self, key: str, default: object | None = None) -> dict[str, object]:
        return {}


class _Service(ServiceGovernanceBase):
    def _perform_health_check(self) -> dict[str, object]:
        return {"status": "healthy"}

    def _perform_shutdown(self) -> None:
        self.closed = True


def test_service_factory_lifecycle_methods_use_none_return_contract() -> None:
    registry_hints = get_type_hints(ServiceRegistry.register_service)
    shutdown_hints = get_type_hints(ServiceRegistry.shutdown_all_services)
    factory_init_hints = get_type_hints(ServiceGovernanceFactory.__init__)
    factory_register_hints = get_type_hints(ServiceGovernanceFactory.register_service)
    factory_shutdown_hints = get_type_hints(ServiceGovernanceFactory.shutdown)
    reset_hints = get_type_hints(reset_service_factory)

    assert registry_hints["return"] is type(None)
    assert shutdown_hints["return"] is type(None)
    assert factory_init_hints["config_manager"] == _ConfigManagerLike | None
    assert factory_register_hints["return"] is type(None)
    assert factory_shutdown_hints["return"] is type(None)
    assert reset_hints["return"] is type(None)


def test_service_factory_register_and_shutdown_preserves_behavior() -> None:
    factory = ServiceGovernanceFactory(config_manager=_ConfigManager())
    service = _Service("demo", config_manager=_ConfigManager())

    factory.register_service(service)
    assert factory.get_service("demo") is service

    factory.shutdown()
    assert getattr(service, "closed", False) is True
    assert factory.list_services() == []


def test_service_factory_forwards_explicit_audit_dependency() -> None:
    audit_service = _AuditService()
    factory = ServiceGovernanceFactory(
        config_manager=_ConfigManager(),
        audit_service=audit_service,
    )

    service = factory.create_service(_Service, "audited_service")

    assert service._audit_service is audit_service  # noqa: SLF001


def test_resolve_service_factory_uses_explicit_factory() -> None:
    factory = ServiceGovernanceFactory(config_manager=_ConfigManager())
    try:
        assert resolve_service_factory(factory) is factory
    finally:
        factory.shutdown()


def test_resolve_service_factory_uses_owner_factory() -> None:
    factory = ServiceGovernanceFactory(config_manager=_ConfigManager())
    owner = type("Owner", (), {"service_factory": factory})()
    try:
        assert resolve_service_factory(owner=owner) is factory
    finally:
        factory.shutdown()


def test_get_service_factory_returns_container_singleton() -> None:
    reset_service_factory()
    first = get_service_factory()
    second = get_service_factory()
    assert first is second
    reset_service_factory()

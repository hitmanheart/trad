"""
文件路径：tests/unit/zcore/test_service_base_logging.py
文件名：test_service_base_logging.py
文件职责：覆盖 zcore.rules.governance.service_base 中本轮 G004 日志位点，确保参数化日志替换后配置降级文案保持稳定。
"""

from __future__ import annotations

import ast
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import get_args, get_origin, get_type_hints

import pytest

from share.types import ServiceHealthStatus
from zcore.rules.governance.service_base import JsonDict, ServiceGovernanceBase, _ConfigManagerLike


class _BrokenConfigManager:
    def get_config(self, key_path: str, default: object | None = None) -> object:
        _ = key_path, default
        raise RuntimeError("config boom")


class _DummyGovernanceService(ServiceGovernanceBase):
    def _perform_health_check(self) -> dict[str, object]:
        return {"status": ServiceHealthStatus.HEALTHY}

    def _perform_shutdown(self) -> None:
        self.closed = True


class _AuditService:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def generate_trace_id(self) -> str:
        return "injected-trace-id"

    def log(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object],
        trace_id: str | None = None,
        level: object | None = None,
    ) -> str:
        _ = data, level
        self.events.append((stage, event))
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
        _ = exception, operation, module, additional_data
        self.events.append((stage, "exception"))
        return trace_id or self.generate_trace_id()


def test_service_governance_base_has_a_single_production_definition() -> None:
    root = Path(__file__).resolve().parents[3]
    definitions: list[str] = []

    for package in ("share", "zcore", "zinfra", "zservices", "trad_data", "strategies", "zui"):
        for path in (root / package).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            if any(
                isinstance(node, ast.ClassDef) and node.name == "ServiceGovernanceBase"
                for node in ast.walk(tree)
            ):
                definitions.append(path.relative_to(root).as_posix())

    assert definitions == ["zcore/rules/governance/service_base.py"]


def test_service_governance_base_has_no_container_locator_dependency() -> None:
    root = Path(__file__).resolve().parents[3]
    source = (root / "zcore/rules/governance/service_base.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    assert "get_container" not in source
    assert not any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "get_container"
        for node in ast.walk(tree)
    )


def test_service_governance_base_preserves_explicit_audit_dependency() -> None:
    audit_service = _AuditService()
    service = _DummyGovernanceService("dummy_service", audit_service=audit_service)

    assert service._audit_service is audit_service  # noqa: SLF001
    assert service._init_trace_id == "injected-trace-id"  # noqa: SLF001
    assert ("service_lifecycle", "service_initialized") in audit_service.events


def test_zcore_service_base_config_failure_logging(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)

    service = _DummyGovernanceService("dummy_service", config_manager=_BrokenConfigManager())
    out = service.get_config_value("demo.key", "fallback")

    assert out == "fallback"
    assert "获取配置失败 demo.key: config boom, 使用默认值 fallback" in caplog.text


def test_zcore_service_base_lifecycle_methods_use_typed_contracts() -> None:
    init_hints = get_type_hints(ServiceGovernanceBase.__init__)
    config_value_hints = get_type_hints(ServiceGovernanceBase.get_config_value)
    config_hints = get_type_hints(ServiceGovernanceBase.get_config)
    audit_hints = get_type_hints(ServiceGovernanceBase.audit_operation)
    health_hints = get_type_hints(ServiceGovernanceBase.check_health)
    service_info_hints = get_type_hints(ServiceGovernanceBase.get_service_info)
    shutdown_hints = get_type_hints(ServiceGovernanceBase.shutdown)
    perform_shutdown_hints = get_type_hints(ServiceGovernanceBase._perform_shutdown)

    assert init_hints["config_manager"] == _ConfigManagerLike | None
    assert init_hints["return"] is type(None)
    assert config_value_hints["default"] == object | None
    assert config_value_hints["return"] is object
    assert config_hints["default"] == object | None
    assert config_hints["return"] is object
    data_args = get_args(audit_hints["data"])
    data_mapping = next(arg for arg in data_args if arg is not type(None))
    assert get_origin(data_mapping) is Mapping
    assert get_args(data_mapping)[0] is str
    assert get_args(data_mapping)[1] is object
    assert health_hints["return"] == JsonDict
    assert service_info_hints["return"] == JsonDict
    assert "Callable" in str(get_type_hints(ServiceGovernanceBase.with_monitoring)["return"])
    assert shutdown_hints["return"] is type(None)
    assert perform_shutdown_hints["return"] is type(None)


def test_zcore_service_base_shutdown_preserves_lifecycle_behavior() -> None:
    service = _DummyGovernanceService("dummy_service")
    service.initialize()

    service.shutdown()

    assert service.closed is True
    assert service.is_initialized() is False


def test_zcore_service_base_with_monitoring_preserves_return_value() -> None:
    service = _DummyGovernanceService("dummy_service")

    @service.with_monitoring("demo_operation")
    def _operation(value: object) -> object:
        return value

    marker = object()

    assert _operation(marker) is marker

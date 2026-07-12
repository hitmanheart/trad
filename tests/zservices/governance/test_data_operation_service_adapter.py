#!/usr/bin/env python3
"""DataOperationServiceAdapter tests.

目标：
- 固化"初始化状态口径"：BaseManager/UnifiedManager 的 `is_initialized` 是 bool 属性；
- 防止适配器错误地把 bool 当作可调用导致 scheduler 每日下载任务失败。
"""

from __future__ import annotations

import types

import pytest

import zservices.governance.adapters.data_operation_service_adapter as adapter_mod
from zservices.governance.adapters.data_operation_service_adapter import (
    DataOperationServiceAdapter,
)


class _FakeServiceInitialized:
    def __init__(self, **_kwargs):
        self.is_initialized = True


class _FakeServiceNotInitialized:
    def __init__(self, **_kwargs):
        self.is_initialized = False


class _Boom(Exception):
    pass


class _FakeTaskService:
    is_initialized = True

    def check_task_status(self):
        return {"status": "idle"}

    def stop_task_manager(self):
        return None


class _FakeDataStatusService:
    is_initialized = True

    def __init__(self, *, status: dict[str, object] | None = None, error: Exception | None = None):
        self._status = status or {
            "total_files": 12,
            "latest_date": "2026-05-25",
            "coverage_days": 180,
        }
        self._error = error

    def check_data_status(self):
        if self._error is not None:
            raise self._error
        return self._status


def _make_module_with_service(service_cls: type) -> types.SimpleNamespace:
    return types.SimpleNamespace(DataOperationService=service_cls)


def test_get_service_accepts_bool_is_initialized(monkeypatch):
    """适配器应接受 `is_initialized: bool` 属性，不应以 `is_initialized()` 调用。"""
    adapter = DataOperationServiceAdapter()

    monkeypatch.setattr(
        adapter_mod,
        "_load_data_operation_service_class",
        lambda: _make_module_with_service(_FakeServiceInitialized).DataOperationService,
    )
    monkeypatch.setattr(adapter, "audit_operation", lambda **_kwargs: "trace")
    monkeypatch.setattr(adapter, "audit_exception", lambda **_kwargs: "trace")

    service = adapter._get_service()
    assert service.is_initialized is True


def test_get_service_raises_when_not_initialized(monkeypatch):
    """当服务未初始化时，适配器应显式失败（fail-fast），避免静默降级。"""
    adapter = DataOperationServiceAdapter()

    monkeypatch.setattr(
        adapter_mod,
        "_load_data_operation_service_class",
        lambda: _make_module_with_service(_FakeServiceNotInitialized).DataOperationService,
    )
    monkeypatch.setattr(adapter, "audit_operation", lambda **_kwargs: "trace")
    monkeypatch.setattr(adapter, "audit_exception", lambda **_kwargs: "trace")

    with pytest.raises(RuntimeError, match="初始化状态异常"):
        adapter._get_service()


def test_handle_governed_operation_exception_updates_metrics_and_audits(monkeypatch):
    adapter = DataOperationServiceAdapter()
    calls: list[dict[str, object]] = []

    monkeypatch.setattr(
        adapter,
        "audit_exception",
        lambda **kwargs: calls.append(kwargs),
    )

    start_time = adapter._start_governed_operation()[1]
    adapter._handle_governed_operation_exception(
        operation_type="unified_download",
        operation="trigger_unified_download",
        start_time=start_time,
        exception=_Boom("x"),
        trace_id="trace-1",
        additional_data={"dry_run": True},
    )

    assert adapter.get_metrics()["failed_operations"] == 1
    assert calls
    payload = calls[0]
    assert payload["operation"] == "trigger_unified_download"
    assert payload["trace_id"] == "trace-1"
    assert payload["additional_data"]["dry_run"] is True
    assert "operation_time_seconds" in payload["additional_data"]


def test_check_task_status_uses_lightweight_wrapper(monkeypatch):
    adapter = DataOperationServiceAdapter()
    service = _FakeTaskService()

    monkeypatch.setattr(adapter, "_get_service", lambda: service)
    monkeypatch.setattr(adapter, "audit_operation", lambda **_kwargs: "trace")
    monkeypatch.setattr(adapter, "audit_exception", lambda **_kwargs: "trace")

    out = adapter.check_task_status()
    assert out == {"status": "idle"}


def test_stop_task_manager_uses_lightweight_wrapper(monkeypatch):
    adapter = DataOperationServiceAdapter()
    service = _FakeTaskService()
    calls: list[str] = []

    def _stop():
        calls.append("stopped")

    service.stop_task_manager = _stop

    monkeypatch.setattr(adapter, "_get_service", lambda: service)
    monkeypatch.setattr(adapter, "audit_operation", lambda **_kwargs: "trace")
    monkeypatch.setattr(adapter, "audit_exception", lambda **_kwargs: "trace")

    adapter.stop_task_manager()
    assert calls == ["stopped"]


def test_check_data_status_uses_monitored_wrapper(monkeypatch):
    adapter = DataOperationServiceAdapter()
    service = _FakeDataStatusService()
    audit_calls: list[dict[str, object]] = []

    monkeypatch.setattr(adapter, "_get_service", lambda: service)
    monkeypatch.setattr(
        adapter,
        "audit_operation",
        lambda **kwargs: audit_calls.append(kwargs),
    )
    monkeypatch.setattr(adapter, "audit_exception", lambda **_kwargs: "trace")

    out = adapter.check_data_status()

    assert out["total_files"] == 12
    assert adapter.get_metrics()["successful_operations"] == 1
    assert adapter.get_metrics()["operations_by_type"]["status_check"] == 1
    assert audit_calls
    assert audit_calls[0]["operation"] == "check_data_status"
    assert audit_calls[0]["data"]["coverage_days"] == 180
    assert "operation_time_seconds" in audit_calls[0]["data"]


def test_check_data_status_failure_updates_metrics_and_audits(monkeypatch):
    adapter = DataOperationServiceAdapter()
    service = _FakeDataStatusService(error=RuntimeError("status boom"))
    audit_calls: list[dict[str, object]] = []

    monkeypatch.setattr(adapter, "_get_service", lambda: service)
    monkeypatch.setattr(adapter, "audit_operation", lambda **_kwargs: "trace")
    monkeypatch.setattr(
        adapter,
        "audit_exception",
        lambda **kwargs: audit_calls.append(kwargs),
    )

    with pytest.raises(RuntimeError, match="status boom"):
        adapter.check_data_status()

    assert adapter.get_metrics()["failed_operations"] == 1
    assert adapter.get_metrics()["operations_by_type"]["status_check"] == 1
    assert audit_calls
    assert audit_calls[0]["operation"] == "check_data_status"
    assert "operation_time_seconds" in audit_calls[0]["additional_data"]


def test_build_health_check_status_details_returns_degraded_when_status_has_error() -> None:
    status, details = DataOperationServiceAdapter._build_health_check_status_details(
        {"error": "data boom"},
        {"status": "error", "error": "task boom"},
    )

    assert status == adapter_mod.ServiceHealthStatus.DEGRADED
    assert details["data_status_error"] == "data boom"
    assert details["task_status"] == "error"
    assert details["task_error"] == "task boom"


def test_build_health_check_status_details_returns_healthy_summary() -> None:
    status, details = DataOperationServiceAdapter._build_health_check_status_details(
        {"total_files": 5, "latest_date": "2026-05-25", "coverage_days": 90},
        {"status": "idle"},
    )

    assert status == adapter_mod.ServiceHealthStatus.HEALTHY
    assert details["data_status"] == "正常"
    assert details["task_status"] == "idle"
    data_summary = details["data_summary"]
    assert isinstance(data_summary, dict)
    assert data_summary["total_files"] == 5

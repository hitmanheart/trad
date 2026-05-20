#!/usr/bin/env python3
"""DataOperationServiceAdapter tests.

目标：
- 固化“初始化状态口径”：BaseManager/UnifiedManager 的 `is_initialized` 是 bool 属性；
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

"""
文件路径：tests/unit/zui/test_ui_base_logging.py
文件名：test_ui_base_logging.py
文件职责：验证 BaseUIComponent 在安全渲染失败路径下使用正式日志，而不是 logging f-string。
"""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from zui.base import ui_base


class _DummyRefreshManager:
    def should_refresh_component(self, _component_name: str) -> bool:
        return False

    def mark_component_refreshed(self, _component_name: str) -> None:
        return None

    def force_refresh_component(self, _component_name: str) -> None:
        return None


class _BrokenComponent(ui_base.BaseUIComponent):
    def render(self, context=None):  # noqa: ANN001, ANN201
        _ = context
        raise RuntimeError("boom")


def test_base_ui_component_safe_render_logs_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    errors: list[str] = []
    monkeypatch.setattr(
        ui_base,
        "st",
        SimpleNamespace(session_state={}, error=errors.append),
        raising=True,
    )
    monkeypatch.setattr(
        ui_base,
        "resolve_shared_refresh_manager",
        lambda: _DummyRefreshManager(),
        raising=True,
    )
    caplog.set_level(logging.ERROR)

    component = _BrokenComponent(component_name="broken_component")

    assert component.safe_render() is False
    assert "组件 broken_component 渲染失败: boom" in caplog.text
    assert errors == ["组件渲染失败: boom"]


def test_base_ui_component_uses_shared_refresh_resolver_not_uninitialized_web_manager() -> None:
    source = Path("zui/base/ui_base.py").read_text(encoding="utf-8")

    assert "get_web_performance_manager" not in source
    assert "resolve_shared_refresh_manager" in source

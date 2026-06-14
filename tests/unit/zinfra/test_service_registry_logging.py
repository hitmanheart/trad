"""
文件路径：tests/unit/zinfra/test_service_registry_logging.py
文件名：test_service_registry_logging.py
文件职责：覆盖 zinfra.registry.service_registry 中本轮 G004 日志位点，确保服务注册调试/覆盖告警文案保持稳定。
"""

from __future__ import annotations

import logging

import pytest

from zinfra.registry.service_registry import ServiceRegistry


def test_service_registry_logs_registration_and_override(caplog: pytest.LogCaptureFixture) -> None:
    registry = ServiceRegistry()
    caplog.set_level(logging.DEBUG)

    registry.register(str, object(), "demo_service")
    registry.register(str, object(), "demo_service")

    assert "已注册服务: demo_service" in caplog.text
    assert "服务 demo_service 已存在，将覆盖" in caplog.text

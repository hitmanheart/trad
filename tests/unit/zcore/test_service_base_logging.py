"""
文件路径：tests/unit/zcore/test_service_base_logging.py
文件名：test_service_base_logging.py
文件职责：覆盖 zcore.rules.governance.service_base 中本轮 G004 日志位点，确保参数化日志替换后配置降级文案保持稳定。
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from share.types import ServiceHealthStatus
from zcore.rules.governance.service_base import ServiceGovernanceBase


class _BrokenConfigManager:
    def get_config(self, key_path: str, default: Any = None) -> Any:
        _ = key_path, default
        raise RuntimeError("config boom")


class _DummyGovernanceService(ServiceGovernanceBase):
    def _perform_health_check(self) -> dict[str, Any]:
        return {"status": ServiceHealthStatus.HEALTHY}

    def _perform_shutdown(self) -> None:
        return None


def test_zcore_service_base_config_failure_logging(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)

    service = _DummyGovernanceService("dummy_service", config_manager=_BrokenConfigManager())
    out = service.get_config_value("demo.key", "fallback")

    assert out == "fallback"
    assert "获取配置失败 demo.key: config boom, 使用默认值 fallback" in caplog.text

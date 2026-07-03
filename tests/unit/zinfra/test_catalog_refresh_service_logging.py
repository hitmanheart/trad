"""
文件路径：tests/unit/zinfra/test_catalog_refresh_service_logging.py
文件名：test_catalog_refresh_service_logging.py
文件职责：覆盖 zinfra.persistence.catalog_refresh_service 中本轮 T201 收口位点，确保刷新异常时日志文案保持稳定。
"""

from __future__ import annotations

import logging
from threading import Event
from typing import cast

import pytest

from zinfra.persistence.catalog_refresh_service import CatalogRefreshService


class _SinglePassStopEvent:
    def __init__(self) -> None:
        self._checks = 0

    def is_set(self) -> bool:
        self._checks += 1
        return self._checks > 1

    def wait(self, timeout: float) -> bool:
        _ = timeout
        return False


def test_catalog_refresh_service_logs_refresh_error(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.WARNING)
    service = CatalogRefreshService()
    service._stop_event = cast(Event, _SinglePassStopEvent())

    def _boom() -> None:
        raise RuntimeError("refresh boom")

    monkeypatch.setattr(service, "_perform_refresh", _boom)

    service._refresh_loop()

    assert "刷新错误: refresh boom" in caplog.text

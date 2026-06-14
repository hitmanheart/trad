"""
文件路径：tests/unit/zinfra/test_refresh_scheduler_logging.py
文件名：test_refresh_scheduler_logging.py
文件职责：覆盖 refresh_scheduler 中本轮 G004 日志位点，确保 scheduler loop 异常时的可观测语义保持稳定。
"""

from __future__ import annotations

import logging

import pytest

from zinfra.web_performance.smart_refresh_engine.refresh_scheduler import RefreshScheduler


class _BrokenLock:
    def __enter__(self) -> None:
        raise AttributeError("lock boom")

    def __exit__(self, exc_type, exc, tb) -> bool:
        _ = exc_type, exc, tb
        return False


def test_refresh_scheduler_logs_recoverable_loop_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    scheduler = RefreshScheduler({"check_interval": 0.0})
    scheduler.is_running = True
    scheduler.queue_lock = _BrokenLock()  # type: ignore[assignment]

    def _stop_after_error(_seconds: float) -> None:
        scheduler.is_running = False

    monkeypatch.setattr(
        "zinfra.web_performance.smart_refresh_engine.refresh_scheduler.time.sleep",
        _stop_after_error,
    )

    scheduler._scheduler_loop()

    assert "Scheduler loop error: lock boom" in caplog.text

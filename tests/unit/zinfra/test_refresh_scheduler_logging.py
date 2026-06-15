"""
文件路径：tests/unit/zinfra/test_refresh_scheduler_logging.py
文件名：test_refresh_scheduler_logging.py
文件职责：覆盖 refresh_scheduler 中本轮 G004 日志位点，确保 scheduler loop 异常时的可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from types import TracebackType
from unittest.mock import Mock

import pytest

from share.types import TaskStatus
from zinfra.web_performance.smart_refresh_engine.refresh_scheduler import RefreshScheduler


class _BrokenLock:
    def __enter__(self) -> None:
        raise AttributeError("lock boom")

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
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


def test_refresh_scheduler_marks_recoverable_task_error_as_failed() -> None:
    scheduler = RefreshScheduler({"check_interval": 0.0})
    task_id = scheduler.schedule_task("component", lambda: (_ for _ in ()).throw(ValueError("task boom")))
    task = scheduler.task_queue.pop()
    scheduler.executor.submit = Mock(side_effect=lambda callback: callback())  # type: ignore[method-assign]

    scheduler._execute_task(task)

    assert task.task_id == task_id
    assert task.status == TaskStatus.FAILED
    assert isinstance(task.error, ValueError)


def test_refresh_scheduler_reraises_non_recoverable_task_error() -> None:
    scheduler = RefreshScheduler({"check_interval": 0.0})
    scheduler.schedule_task("component", lambda: (_ for _ in ()).throw(SystemExit("stop")))
    task = scheduler.task_queue.pop()
    scheduler.executor.submit = Mock(side_effect=lambda callback: callback())  # type: ignore[method-assign]

    with pytest.raises(SystemExit):
        scheduler._execute_task(task)

    assert task.status == TaskStatus.FAILED
    assert isinstance(task.error, SystemExit)

"""
文件路径：tests/unit/zservices/jobs/test_scheduler_misfire_defaults.py
文件名：test_scheduler_misfire_defaults.py
文件职责：验证 DataUpdateScheduler 显式放宽 APScheduler cron misfire 容错时间，避免轻微延迟直接跳过正式调度任务。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig


def test_scheduler_uses_explicit_misfire_grace_time_default(tmp_path: Path) -> None:
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    assert scheduler.scheduler._job_defaults["misfire_grace_time"] == 300
    assert scheduler.scheduler._job_defaults["coalesce"] is True
    assert scheduler.scheduler._job_defaults["max_instances"] == 1


def test_scheduler_uses_custom_misfire_grace_time(tmp_path: Path) -> None:
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(
            history_dir=str(tmp_path / "history"),
            schedule_misfire_grace_time=45,
        ),
    )

    assert scheduler.scheduler._job_defaults["misfire_grace_time"] == 45


def test_scheduler_passes_misfire_grace_time_to_cron_jobs(tmp_path: Path, monkeypatch) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    added_jobs: list[dict[str, Any]] = []

    class _DummyBackgroundScheduler:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._job_defaults = dict(kwargs.get("job_defaults") or {})

        def add_job(self, *args: Any, **kwargs: Any) -> None:
            added_jobs.append(dict(kwargs))

        def start(self) -> None:
            return None

    class _DummyThread:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            return None

        def start(self) -> None:
            return None

    monkeypatch.setattr(core_mixin, "BackgroundScheduler", _DummyBackgroundScheduler)
    monkeypatch.setattr(core_mixin.threading, "Thread", _DummyThread)
    monkeypatch.setattr(
        DataUpdateScheduler,
        "_reconcile_trad_data_snapshot_on_startup",
        lambda self: {},
    )
    monkeypatch.setattr(
        DataUpdateScheduler,
        "_repair_recent_trading_plan_chain_gaps_on_startup",
        lambda self, **kwargs: {"status": "skipped"},
    )

    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(
            history_dir=str(tmp_path / "history"),
            schedule_config={"daily_workflow": "30 17 * * mon-fri"},
        ),
    )

    scheduler.initialize()

    assert len(added_jobs) == 1
    assert added_jobs[0]["id"] == "daily_workflow"
    assert added_jobs[0]["misfire_grace_time"] == 300
    assert added_jobs[0]["coalesce"] is True
    assert added_jobs[0]["max_instances"] == 1

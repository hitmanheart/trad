"""
文件路径：tests/unit/zservices/jobs/test_scheduler_scheduled_task_contract.py
文件名：test_scheduler_scheduled_task_contract.py
文件职责：验证 `_create_scheduled_task()` 通过统一 `create_task` 入口创建 cron 任务时，
默认 task type 参数会真实进入 metadata，且 cron 专属 metadata 不会丢失。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest

from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.task_defs import TaskPriority


def test_create_scheduled_task_keeps_default_metadata_for_plain_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("daily_basic_update")

    queue = cast(Any, scheduler).task_queues[TaskPriority.NORMAL]
    assert len(queue) == 1
    task = queue[0]
    assert task.metadata["data_type"] == "stock"
    assert task.metadata["use_full_market"] is True
    assert task.metadata["description"] == "更新基本面数据"


def test_create_scheduled_task_keeps_default_and_custom_metadata_for_special_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_core_mixin as core_mixin

    monkeypatch.setattr(core_mixin, "is_daily_scheduler_enabled", lambda: True)
    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )

    scheduler._create_scheduled_task("weekly_governance_review")

    queue = cast(Any, scheduler).task_queues[TaskPriority.NORMAL]
    assert len(queue) == 1
    task = queue[0]
    assert task.metadata["data_type"] == "governance"
    assert task.metadata["use_full_market"] is False
    assert task.metadata["description"] == "周评审一键治理产物生成（facts-only, monitoring-only）"
    assert task.metadata["schedule_job_id"] == "weekly_governance_review"

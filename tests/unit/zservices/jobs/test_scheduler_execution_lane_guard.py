"""
文件路径：tests/unit/zservices/jobs/test_scheduler_execution_lane_guard.py
文件名：test_scheduler_execution_lane_guard.py
文件职责：验证 data_update_scheduler 对重研究任务 execution_lane 的执行前护栏。
"""

from __future__ import annotations

from collections import deque
from types import SimpleNamespace

import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.runner import get_runnable_tasks
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Logger:
    def info(self, *_args: object, **_kwargs: object) -> None:
        return None


class _Scheduler:
    TaskStatus = TaskStatus

    def __init__(self, task: DataUpdateTask) -> None:
        self.task_queues: dict[TaskPriority, deque[DataUpdateTask]] = {
            TaskPriority.LOW: deque([task])
        }
        self.config = SimpleNamespace(max_concurrent_tasks=1)
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.logger = _Logger()
        self.persisted = 0

    def _persist_task_history(self, _task: DataUpdateTask) -> None:
        self.persisted += 1


def test_get_runnable_tasks_defers_research_iofast_task_on_formal_lane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SCHEDULER_EXECUTION_LANE", raising=False)
    task = DataUpdateTask(
        task_id="task-research",
        task_type=DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE,
        priority=TaskPriority.LOW,
        metadata={
            "execution_lane": "research_iofast",
            "preferred_container": "scheduler_iofast",
        },
    )
    scheduler = _Scheduler(task)

    runnable = get_runnable_tasks(scheduler)

    assert runnable == []
    assert list(scheduler.task_queues[TaskPriority.LOW]) == [task]
    assert task.metadata["lane_guard_status"] == "deferred"
    assert task.metadata["lane_guard_reason"] == "execution_lane_mismatch"
    assert task.metadata["lane_guard_required"] == "research_iofast"
    assert task.metadata["lane_guard_current"] == "formal"
    assert scheduler.persisted == 1


def test_get_runnable_tasks_allows_research_iofast_task_on_matching_lane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    task = DataUpdateTask(
        task_id="task-research",
        task_type=DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE,
        priority=TaskPriority.LOW,
        metadata={"execution_lane": "research_iofast"},
    )
    scheduler = _Scheduler(task)

    runnable = get_runnable_tasks(scheduler)

    assert runnable == [task]
    assert list(scheduler.task_queues[TaskPriority.LOW]) == []
    assert "lane_guard_status" not in task.metadata

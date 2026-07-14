"""
文件路径：tests/unit/zservices/jobs/test_scheduler_task_state_service.py
文件名：test_scheduler_task_state_service.py
文件职责：验证 SchedulerTaskStateService 在不破坏旧属性入口的前提下，能接管任务状态 owner。
"""

from __future__ import annotations

import json
import logging
import threading
from collections import deque
from contextlib import AbstractContextManager
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.scheduler_task_state_service import (
    SchedulerTaskStateService,
    _SchedulerTaskStateHost,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _SchedulerConfig(SimpleNamespace):
    history_dir: str
    history_retention_days: int


class _Host:
    def __init__(self, tmp_path: Path) -> None:
        self.logger = logging.getLogger(__name__)
        self.lock: AbstractContextManager[object] = threading.Lock()
        self.config = _SchedulerConfig(
            history_dir=str(tmp_path / "history"),
            history_retention_days=30,
        )
        self.task_queues: dict[TaskPriority, deque[DataUpdateTask]] = {}
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}
        self.scheduler_boot_id = "test-boot"
        self.scheduler_started_at_utc = "2026-01-01T00:00:00Z"
        Path(self.config.history_dir).mkdir(parents=True, exist_ok=True)


def _service(host: _Host) -> SchedulerTaskStateService:
    return SchedulerTaskStateService(host=cast(_SchedulerTaskStateHost, host))


def test_scheduler_constructs_task_state_with_explicit_factory(tmp_path: Path) -> None:
    created: list[SchedulerTaskStateService] = []

    def create_task_state_service(*, host: _SchedulerTaskStateHost) -> SchedulerTaskStateService:
        service = SchedulerTaskStateService(host=host)
        created.append(service)
        return service

    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
        task_state_service_factory=create_task_state_service,
    )

    assert scheduler._get_task_state_service() is created[0]
    assert scheduler.task_queues


def test_task_state_service_initializes_compatibility_aliases(tmp_path: Path) -> None:
    host = _Host(tmp_path)
    service = _service(host)

    service.initialize_state()

    assert isinstance(host.task_queues, dict)
    assert set(host.task_queues.keys()) == {
        TaskPriority.EMERGENCY,
        TaskPriority.HIGH,
        TaskPriority.NORMAL,
        TaskPriority.LOW,
    }
    assert host.running_tasks == {}
    assert host.completed_tasks == {}
    assert host.pending_workflow_tasks == {}


def test_task_state_service_reads_completed_task_from_task_map(tmp_path: Path) -> None:
    host = _Host(tmp_path)
    service = _service(host)
    service.initialize_state()
    task = DataUpdateTask(
        task_id="completed-task",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={"workflow_id": "wf-1"},
    )
    host.completed_tasks[task.task_id] = task

    result = service.get_task_status(task.task_id)

    assert result is not None
    assert result["task_id"] == task.task_id
    assert result["metadata"] == {"workflow_id": "wf-1"}


def test_task_state_service_create_task_enqueues_and_persists_history(tmp_path: Path) -> None:
    host = _Host(tmp_path)
    service = _service(host)
    service.initialize_state()

    task_id = service.create_task(
        DataUpdateTaskType.RL_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"trace": "x"},
        depends_on=["dep-1"],
    )

    queue = host.task_queues[TaskPriority.NORMAL]
    assert len(queue) == 1
    assert queue[0].task_id == task_id
    assert task_id in host.pending_workflow_tasks

    history_path = Path(host.config.history_dir) / f"{task_id}.json"
    assert history_path.exists()
    payload = json.loads(history_path.read_text(encoding="utf-8"))
    assert payload["task_id"] == task_id
    assert payload["task_type"] == DataUpdateTaskType.RL_TRAINING.value


def test_task_state_service_cancel_task_removes_queued_task(tmp_path: Path) -> None:
    host = _Host(tmp_path)
    service = _service(host)
    service.initialize_state()

    task_id = service.create_task(
        DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={},
    )

    assert service.cancel_task(task_id) is True
    assert len(host.task_queues[TaskPriority.LOW]) == 0


def test_task_state_service_merges_task_type_params_into_metadata_and_supports_task_fields(
    tmp_path: Path,
) -> None:
    host = _Host(tmp_path)
    service = _service(host)
    service.initialize_state()

    task_id = service.create_task(
        DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.HIGH,
        metadata={"description": "手工覆盖描述", "download_mode": "daily"},
        data_type="custom_stock",
        max_retries=2,
    )

    task = host.task_queues[TaskPriority.HIGH][0]
    assert task.task_id == task_id
    assert task.max_retries == 2
    assert task.metadata["data_type"] == "custom_stock"
    assert task.metadata["use_full_market"] is True
    assert task.metadata["description"] == "手工覆盖描述"
    assert task.metadata["download_mode"] == "daily"

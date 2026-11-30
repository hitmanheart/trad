"""
文件路径：tests/unit/zservices/jobs/test_scheduler_execution_lane_guard.py
文件名：test_scheduler_execution_lane_guard.py
文件职责：验证 data_update_scheduler 对重研究任务 execution_lane 的执行前护栏。
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from typing import TYPE_CHECKING, TypeGuard, cast

import pytest

from share.types import DataType, TaskStatus
from zservices.jobs.data_update_scheduler import research_iofast_runner, runner
from zservices.jobs.data_update_scheduler.runner import execute_task, expire_timed_out_running_tasks, get_runnable_tasks
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority

if TYPE_CHECKING:
    from zservices.jobs.data_update_scheduler.runner import _LegacySchedulerRunnerHost


class _Logger:
    def info(self, *_args: object, **_kwargs: object) -> None:
        return None

    def warning(self, *_args: object, **_kwargs: object) -> None:
        return None

    def error(self, *_args: object, **_kwargs: object) -> None:
        return None

    def debug(self, *_args: object, **_kwargs: object) -> None:
        return None


class _Scheduler:
    TaskStatus = TaskStatus

    def __init__(self, task: DataUpdateTask) -> None:
        self.task_queues: dict[TaskPriority, deque[DataUpdateTask]] = {TaskPriority.LOW: deque([task])}
        self.config = SimpleNamespace(max_concurrent_tasks=1, enable_retry=False)
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}
        self.lock = Lock()
        self.task_callbacks: dict[str, list[object]] = {
            "on_task_start": [],
            "on_task_complete": [],
            "on_task_fail": [],
        }
        self.logger = _Logger()
        self.persisted = 0
        self._task_handlers: dict[DataUpdateTaskType, object] = {}

    def _persist_task_history(self, _task: DataUpdateTask) -> None:
        self.persisted += 1


def _runner_host(scheduler: _Scheduler) -> _LegacySchedulerRunnerHost:
    return cast("_LegacySchedulerRunnerHost", scheduler)


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def test_get_runnable_tasks_defers_research_iofast_task_on_formal_lane(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("SCHEDULER_EXECUTION_LANE", raising=False)
    store = research_iofast_runner.ResearchJobStore(root=tmp_path / "research_jobs")
    monkeypatch.setattr(research_iofast_runner, "ResearchJobStore", lambda: store)
    task = DataUpdateTask(
        task_id="task-research",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={
            "execution_lane": "research_iofast",
            "preferred_container": "scheduler_iofast",
        },
    )
    scheduler = _Scheduler(task)

    runnable = get_runnable_tasks(_runner_host(scheduler))

    assert runnable == []
    assert list(scheduler.task_queues[TaskPriority.LOW]) == []
    assert task.metadata["lane_guard_status"] == "research_runner_enqueued"
    assert task.metadata["lane_guard_remove_from_formal_queue"] is True
    assert task.metadata["research_runner"]["job_id"] == "task-research"
    assert store.next_claimable_job_id() == "task-research"
    assert scheduler.persisted == 1


def test_get_runnable_tasks_allows_research_iofast_task_on_matching_lane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    task = DataUpdateTask(
        task_id="task-research",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={"execution_lane": "research_iofast"},
    )
    scheduler = _Scheduler(task)

    runnable = get_runnable_tasks(_runner_host(scheduler))

    assert runnable == [task]
    assert list(scheduler.task_queues[TaskPriority.LOW]) == []
    assert "lane_guard_status" not in task.metadata


def test_expire_timed_out_running_tasks_fails_closed_without_downstream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alerts: list[dict] = []
    monkeypatch.setattr(runner, "write_alert_fact", lambda **kwargs: alerts.append(dict(kwargs)))
    task = DataUpdateTask(
        task_id="stuck-data-collection",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.HIGH,
        started_at=datetime.now() - timedelta(seconds=61),
        status=TaskStatus.RUNNING,
        dependent_tasks=["plan-export"],
    )
    scheduler = _Scheduler(task)
    scheduler.config.task_timeout = 60
    scheduler.running_tasks[task.task_id] = task
    scheduler.task_queues[TaskPriority.LOW].clear()

    expired = expire_timed_out_running_tasks(_runner_host(scheduler))

    assert expired == [task]
    assert task.task_id not in scheduler.running_tasks
    assert scheduler.completed_tasks[task.task_id] is task
    assert task.status == TaskStatus.FAILED
    assert str(task.error_message or "").startswith("scheduler_task_timeout:")
    scheduler_timeout = task.metadata["scheduler_timeout"]
    assert _is_json_dict(scheduler_timeout)
    assert scheduler_timeout["policy"] == "fail_closed_no_downstream"
    assert scheduler.persisted == 1
    assert alerts and alerts[0]["dedupe_key"] == "scheduler_task_timeout:stuck-data-collection"


def test_expire_timed_out_running_tasks_uses_task_timeout_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alerts: list[dict] = []
    monkeypatch.setattr(runner, "write_alert_fact", lambda **kwargs: alerts.append(dict(kwargs)))
    task = DataUpdateTask(
        task_id="long-stock-price",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.HIGH,
        started_at=datetime.now() - timedelta(seconds=121),
        status=TaskStatus.RUNNING,
        metadata={"task_timeout_seconds": 120},
    )
    scheduler = _Scheduler(task)
    scheduler.config.task_timeout = 60
    scheduler.running_tasks[task.task_id] = task
    scheduler.task_queues[TaskPriority.LOW].clear()

    expired = expire_timed_out_running_tasks(_runner_host(scheduler))

    assert expired == [task]
    scheduler_timeout = task.metadata["scheduler_timeout"]
    assert _is_json_dict(scheduler_timeout)
    assert scheduler_timeout["timeout_seconds"] == 120
    assert alerts and alerts[0]["evidence"]["timeout_seconds"] == 120


def test_execute_task_does_not_mark_late_timeout_result_completed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    task = DataUpdateTask(
        task_id="late-task",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.HIGH,
        started_at=datetime.now() - timedelta(seconds=61),
        status=TaskStatus.FAILED,
        metadata={"scheduler_timeout": {"timed_out": True}},
        dependent_tasks=["plan-export"],
    )
    scheduler = _Scheduler(task)
    scheduler.task_queues[TaskPriority.LOW].clear()
    scheduler._task_handlers = {DataUpdateTaskType.STOCK_PRICE: lambda _task, _context: None}

    execute_task(_runner_host(scheduler), task)

    assert task.status == TaskStatus.FAILED
    assert scheduler.completed_tasks == {}
    assert scheduler.persisted == 0


def test_execute_task_preserves_intentional_skipped_status_and_no_downstream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    task = DataUpdateTask(
        task_id="lgbm-waiting-for-adjusted-candidate",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.HIGH,
        dependent_tasks=["deployment"],
    )
    scheduler = _Scheduler(task)
    scheduler.task_queues[TaskPriority.LOW].clear()
    scheduler._task_handlers = {
        DataUpdateTaskType.LGBM_WEEKLY_TRAINING: _skip_handler,
    }

    alerts: list[dict[str, object]] = []
    monkeypatch.setattr(runner, "write_alert_fact", lambda **kwargs: alerts.append(dict(kwargs)))
    execute_task(_runner_host(scheduler), task)

    assert task.status == TaskStatus.SKIPPED
    assert scheduler.completed_tasks[task.task_id] is task
    assert scheduler.persisted == 1
    assert list(scheduler.task_queues[TaskPriority.LOW]) == []
    assert alerts and alerts[0]["dedupe_key"] == f"scheduler_task_skipped_downstream:{task.task_id}"


def _skip_handler(task: DataUpdateTask, _context: object) -> None:
    task.status = TaskStatus.SKIPPED
    task.metadata["skip_downstream"] = True
    task.metadata["scheduler_skip_reason"] = "awaiting_adjusted_price_candidate_oos"


def test_formal_history_reconciliation_failure_is_persisted_and_alerted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alerts: list[dict[str, object]] = []
    monkeypatch.setattr(runner, "write_alert_fact", lambda **kwargs: alerts.append(dict(kwargs)))
    monkeypatch.setattr(runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    task = DataUpdateTask(
        task_id="formal-plan-history-blocked",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.HIGH,
        max_retries=0,
    )
    scheduler = _Scheduler(task)
    scheduler.task_queues[TaskPriority.LOW].clear()

    def _blocked_handler(_task: DataUpdateTask, _context: object) -> None:
        raise RuntimeError("formal_daily_execution_history_reconciliation_required:legacy_official_fill_count=3")

    scheduler._task_handlers = {DataUpdateTaskType.TRADER_PLAN_EXPORT: _blocked_handler}

    execute_task(_runner_host(scheduler), task)

    assert task.status == TaskStatus.FAILED
    assert "formal_daily_execution_history_reconciliation_required" in str(task.error_message or "")
    assert scheduler.completed_tasks[task.task_id] is task
    assert scheduler.persisted == 1
    assert alerts and alerts[0]["dedupe_key"] == f"scheduler_task_failed:{task.task_id}"
    evidence = alerts[0]["evidence"]
    assert _is_json_dict(evidence)
    assert "formal_daily_execution_history_reconciliation_required" in str(evidence.get("error_message") or "")


def test_retry_scheduling_persists_pending_state_before_timer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task = DataUpdateTask(
        task_id="retry-pending-state",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        max_retries=2,
    )
    scheduler = _Scheduler(task)
    scheduler.config.enable_retry = True
    scheduler.config.retry_delay = 30
    timers: list[tuple[object, object]] = []

    class _Timer:
        def __init__(self, delay: object, callback: object, args: list[object]) -> None:
            timers.append((delay, callback))

        def start(self) -> None:
            return None

    monkeypatch.setattr(runner.threading, "Timer", _Timer)

    scheduled = runner._handle_task_retry(_runner_host(scheduler), task)

    assert scheduled is True
    assert task.status == TaskStatus.PENDING
    assert task.metadata["retry_scheduled"] is True
    assert isinstance(task.metadata.get("next_retry_at"), str)
    assert scheduler.persisted == 1
    assert timers and timers[0][0] == 30

    scheduler.task_queues[TaskPriority.LOW].clear()
    retry_callback = timers[0][1]
    assert callable(retry_callback)
    retry_callback(_runner_host(scheduler), task)

    assert task.status == TaskStatus.PENDING
    assert task.metadata["retry_scheduled"] is False
    assert "next_retry_at" not in task.metadata
    assert list(scheduler.task_queues[TaskPriority.LOW]) == [task]
    assert scheduler.persisted == 2


@pytest.mark.parametrize("failed_type", [DataType.CYQ_PERF, DataType.STOCK_TECHNICAL])
def test_retry_scope_targets_complete_blocking_daily_types_and_forces_download(
    monkeypatch: pytest.MonkeyPatch,
    failed_type: DataType,
) -> None:
    task = DataUpdateTask(
        task_id="retry-targeted-daily",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        max_retries=2,
        error_message="daily_data_collection_incomplete: date=2026-09-11; failed_types=1",
        metadata={
            "download_mode": "daily",
            "data_types": [failed_type.value, DataType.THS_DAILY.value],
            "data_collection": {
                "selected_data_types": [failed_type.value, DataType.THS_DAILY.value],
                "blocking_failed_types": [failed_type.value],
                "success": False,
            },
        },
    )
    scheduler = _Scheduler(task)
    scheduler.config.enable_retry = True
    scheduler.config.retry_delay = 30
    timers: list[object] = []

    class _Timer:
        def __init__(self, _delay: object, _callback: object, *, args: list[object]) -> None:
            timers.append(self)

        def start(self) -> None:
            return None

    monkeypatch.setattr(runner.threading, "Timer", _Timer)

    assert runner._handle_task_retry(_runner_host(scheduler), task) is True
    assert task.metadata["data_types"] == [failed_type.value]
    assert task.metadata["force_download"] is True
    data_collection = task.metadata["data_collection"]
    assert isinstance(data_collection, dict)
    assert data_collection["retry_scope"] == [failed_type.value]
    assert data_collection["retry_scope_source"] == "blocking_failed_types"
    assert len(timers) == 1


def test_retry_scope_falls_back_to_full_retry_for_unknown_or_incomplete_failure() -> None:
    task = DataUpdateTask(
        task_id="retry-conservative",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        metadata={
            "download_mode": "daily",
            "data_types": [DataType.CYQ_PERF.value, DataType.THS_DAILY.value],
            "data_collection": {
                "selected_data_types": [DataType.CYQ_PERF.value, DataType.THS_DAILY.value],
                "blocking_failed_types": ["unknown_type"],
                "success": False,
            },
        },
        error_message="daily_data_collection_incomplete: date=2026-09-11; failed_types=1",
    )
    assert runner._prepare_reliable_daily_retry_scope(task) is None
    assert task.metadata["data_types"] == [DataType.CYQ_PERF.value, DataType.THS_DAILY.value]
    assert "force_download" not in task.metadata


def test_retry_scope_rejects_explicit_empty_download_mode() -> None:
    task = DataUpdateTask(
        task_id="retry-empty-mode",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        metadata={
            "download_mode": "",
            "data_collection": {
                "selected_data_types": [DataType.CYQ_PERF.value],
                "blocking_failed_types": [DataType.CYQ_PERF.value],
                "success": False,
            },
        },
        error_message="daily_data_collection_incomplete: date=2026-09-11; failed_types=1",
    )

    assert runner._prepare_reliable_daily_retry_scope(task) is None


def test_retry_scope_preserves_canonical_data_type_dependency_order() -> None:
    task = DataUpdateTask(
        task_id="retry-order",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        error_message="daily_data_collection_incomplete: date=2026-09-11; failed_types=2",
        metadata={
            "download_mode": "daily",
            "data_types": [DataType.SHARE_CAPITAL.value, DataType.STOCK_FUNDAMENTAL.value],
            "data_collection": {
                "selected_data_types": [DataType.SHARE_CAPITAL.value, DataType.STOCK_FUNDAMENTAL.value],
                "blocking_failed_types": [DataType.SHARE_CAPITAL.value, DataType.STOCK_FUNDAMENTAL.value],
                "success": False,
            },
        },
    )

    scope = runner._prepare_reliable_daily_retry_scope(task)

    assert scope == [DataType.STOCK_FUNDAMENTAL.value, DataType.SHARE_CAPITAL.value]
    assert task.metadata["data_types"] == scope


def test_retry_scope_rejects_stale_failure_without_daily_download_error() -> None:
    task = DataUpdateTask(
        task_id="retry-stale",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        error_message="preflight_data_not_ready",
        metadata={
            "download_mode": "daily",
            "data_types": [DataType.CYQ_PERF.value],
            "data_collection": {
                "selected_data_types": [DataType.CYQ_PERF.value],
                "blocking_failed_types": [DataType.CYQ_PERF.value],
                "success": False,
            },
        },
    )

    assert runner._prepare_reliable_daily_retry_scope(task) is None
    assert task.metadata["data_types"] == [DataType.CYQ_PERF.value]
    assert "force_download" not in task.metadata


def test_conservative_retry_restores_original_scope_after_targeted_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task = DataUpdateTask(
        task_id="retry-restore",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.LOW,
        max_retries=2,
        error_message="preflight_data_not_ready",
        metadata={
            "download_mode": "daily",
            "data_types": [DataType.CYQ_PERF.value],
            "force_download": True,
            "data_collection": {
                "retry_original_data_types": [
                    DataType.SHARE_CAPITAL.value,
                    DataType.STOCK_FUNDAMENTAL.value,
                ],
                "retry_original_force_download": False,
            },
        },
    )
    scheduler = _Scheduler(task)
    scheduler.config.enable_retry = True
    scheduler.config.retry_delay = 30

    class _Timer:
        def __init__(self, _delay: object, _callback: object, *, args: list[object]) -> None:
            return None

        def start(self) -> None:
            return None

    monkeypatch.setattr(runner.threading, "Timer", _Timer)
    assert runner._handle_task_retry(_runner_host(scheduler), task) is True
    assert task.metadata["data_types"] == [
        DataType.STOCK_FUNDAMENTAL.value,
        DataType.SHARE_CAPITAL.value,
    ]
    assert task.metadata["force_download"] is False

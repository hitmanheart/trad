"""
文件路径：tests/unit/zservices/jobs/test_scheduler_main_recovery.py
文件名：test_scheduler_main_recovery.py
文件职责：验证 scheduler 重启时只收口被中断的 formal 任务历史，不影响独立 iofast runner。
"""

from __future__ import annotations

import datetime
import json
import threading
from collections import deque
from pathlib import Path

import pytest

import zservices.jobs.data_update_scheduler.__main__ as scheduler_main
from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.__main__ import (
    _reconcile_orphan_training_manifests_if_due,
    _recover_interrupted_task_histories,
    _recover_missed_daily_workflow,
    _recover_missed_trading_calendar_update,
    _recover_scheduled_task_retries,
    _scheduler_source_fingerprint,
    _write_scheduler_heartbeat,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _DailyWorkflowSchedulerStub:
    class _Config:
        schedule_config = {"daily_workflow": "30 17 * * mon-fri"}

    config = _Config()

    def __init__(self) -> None:
        self.created: list[dict[str, str]] = []
        self.running_tasks: dict[str, object] = {}
        self.pending_workflow_tasks: dict[str, object] = {}
        self.task_queues: dict[str, list[object]] = {}

    def create_daily_workflow(
        self, *, as_of_date: str, workflow_id: str, force: bool = False
    ) -> str:
        _ = force
        self.created.append({"as_of_date": as_of_date, "workflow_id": workflow_id})
        return workflow_id


class _CalendarRecoverySchedulerStub:
    class _Config:
        schedule_config = {"weekly_trading_calendar_update": "50 3 * * sun"}

    config = _Config()

    def __init__(self) -> None:
        self.created: list[dict[str, object]] = []

    def create_task(self, task_type: object, **kwargs: object) -> str:
        self.created.append({"task_type": task_type, **kwargs})
        return "calendar-recovery-task"


class _RetryRecoverySchedulerStub:
    TaskStatus = TaskStatus

    class _Logger:
        def info(self, _message: object, *_args: object, **_kwargs: object) -> None:
            return None

        def error(self, _message: object, *_args: object, **_kwargs: object) -> None:
            return None

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.logger = self._Logger()
        self.task_queues = {priority: deque() for priority in TaskPriority}
        self.running_tasks: dict[str, object] = {}
        self.completed_tasks: dict[str, object] = {}
        self.pending_workflow_tasks: dict[str, object] = {}
        self.persisted: list[object] = []
        self.history_dir: Path | None = None

    def _persist_task_history(self, task: object) -> None:
        self.persisted.append(task)
        if self.history_dir is None:
            return
        task_id = getattr(task, "task_id", None)
        if not isinstance(task_id, str):
            return
        path = self.history_dir / f"{task_id}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["status"] = getattr(getattr(task, "status", None), "value", None)
        payload["metadata"] = getattr(task, "metadata", {})
        payload["error_message"] = getattr(task, "error_message", None)
        _write_history(path, payload)


def _write_history(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_orphan_training_reconciliation_runs_only_at_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(
        scheduler_main,
        "reconcile_orphan_training_run_manifests",
        lambda **kwargs: calls.append(1) or {"recovered_count": 0},
    )

    last = _reconcile_orphan_training_manifests_if_due(
        last_run_monotonic=100.0,
        now_monotonic=399.0,
    )
    assert last == 100.0
    assert calls == []

    last = _reconcile_orphan_training_manifests_if_due(
        last_run_monotonic=100.0,
        now_monotonic=400.0,
    )
    assert last == 400.0
    assert calls == [1]


@pytest.mark.parametrize(
    ("argv", "exit_code"),
    [(["--help"], 0), (["--unknown-scheduler-option"], 2)],
)
def test_scheduler_cli_exits_before_startup_for_help_or_unknown_args(
    argv: list[str],
    exit_code: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _unexpected_startup() -> tuple[str, int]:
        raise AssertionError("scheduler startup must not run for CLI-only requests")

    monkeypatch.setattr(scheduler_main, "_scheduler_source_fingerprint", _unexpected_startup)
    with pytest.raises(SystemExit) as exc_info:
        scheduler_main.main(argv)

    assert exc_info.value.code == exit_code


def test_scheduler_rejects_iofast_before_formal_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")

    def _unexpected_startup() -> tuple[str, int]:
        raise AssertionError("formal scheduler startup must not run on iofast")

    monkeypatch.setattr(scheduler_main, "_scheduler_source_fingerprint", _unexpected_startup)
    assert scheduler_main.main([]) == 2


def test_recover_interrupted_task_histories_only_closes_formal_running_tasks(tmp_path: Path) -> None:
    formal = tmp_path / "formal_running.json"
    iofast = tmp_path / "iofast_running.json"
    completed = tmp_path / "completed.json"
    _write_history(formal, {"status": "running", "metadata": {"workflow_id": "formal"}})
    _write_history(
        iofast,
        {
            "status": "running",
            "metadata": {"execution_lane": "research_iofast", "workflow_id": "research"},
        },
    )
    _write_history(completed, {"status": "completed", "metadata": {}})

    assert _recover_interrupted_task_histories(
        history_dir=tmp_path,
        recovered_at_utc="2026-07-17T18:30:00+00:00",
    ) == 1

    formal_payload = json.loads(formal.read_text(encoding="utf-8"))
    assert formal_payload["status"] == "failed"
    assert formal_payload["error_message"] == "scheduler_interrupted_before_task_completion"
    assert formal_payload["completed_at"] == "2026-07-17T18:30:00+00:00"
    assert formal_payload["metadata"]["scheduler_restart_recovery"] == {
        "status": "interrupted",
        "recovered_at_utc": "2026-07-17T18:30:00+00:00",
    }
    assert json.loads(iofast.read_text(encoding="utf-8"))["status"] == "running"
    assert json.loads(completed.read_text(encoding="utf-8"))["status"] == "completed"


def test_recover_scheduled_task_retries_requeues_only_expired_formal_retry(tmp_path: Path) -> None:
    retry_path = tmp_path / "retry-task.json"
    retry_ready_path = tmp_path / "retry-ready-task.json"
    ignored_pending = tmp_path / "ordinary-pending.json"
    ignored_iofast = tmp_path / "iofast-retry.json"
    _write_history(
        retry_path,
        {
            "task_id": "retry-task",
            "task_type": DataUpdateTaskType.STOCK_PRICE.value,
            "priority": TaskPriority.HIGH.value,
            "status": "pending",
            "created_at": "2026-11-14T01:00:00",
            "started_at": "2026-11-14T01:05:00",
            "retry_count": 1,
            "max_retries": 5,
            "metadata": {
                "retry_scheduled": True,
                "next_retry_at": "2026-11-14T02:00:00Z",
                "request_id": "quarterly-repair",
            },
            "error_message": "provider temporarily unavailable",
            "depends_on": [],
            "dependent_tasks": [],
        },
    )
    _write_history(
        retry_ready_path,
        {
            "task_id": "retry-ready-task",
            "task_type": DataUpdateTaskType.STOCK_PRICE.value,
            "priority": TaskPriority.HIGH.value,
            "status": "pending",
            "created_at": "2026-11-14T01:00:00Z",
            "retry_count": 5,
            "max_retries": 5,
            "metadata": {"retry_scheduled": False, "request_id": "retry-ready"},
        },
    )
    _write_history(
        ignored_pending,
        {"task_id": "ordinary-pending", "status": "pending", "metadata": {"retry_scheduled": False}},
    )
    _write_history(
        ignored_iofast,
        {
            "task_id": "iofast-retry",
            "task_type": DataUpdateTaskType.RL_TRAINING.value,
            "priority": TaskPriority.HIGH.value,
            "status": "pending",
            "created_at": "2026-11-14T01:00:00Z",
            "retry_count": 1,
            "max_retries": 5,
            "metadata": {
                "retry_scheduled": True,
                "next_retry_at": "2026-11-14T02:00:00Z",
                "execution_lane": "research_iofast",
            },
        },
    )
    scheduler = _RetryRecoverySchedulerStub()
    scheduler.history_dir = tmp_path
    for task_id, status, retry_count in (("over-budget", "pending", 6), ("terminal", "failed", 5)):
        payload = json.loads(retry_path.read_text(encoding="utf-8"))
        payload.update(task_id=task_id, status=status, retry_count=retry_count)
        _write_history(tmp_path / f"{task_id}.json", payload)

    recovered = _recover_scheduled_task_retries(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 11, 15, 0, 0, tzinfo=datetime.timezone.utc),
    )

    assert recovered == 2
    queue = scheduler.task_queues[TaskPriority.HIGH]
    assert len(queue) == 2
    tasks_by_id = {task.task_id: task for task in queue}
    task = tasks_by_id["retry-task"]
    assert task.task_id == "retry-task"
    assert task.task_type == DataUpdateTaskType.STOCK_PRICE
    assert task.retry_count == 1
    assert task.error_message is None
    assert task.metadata["retry_scheduled"] is False
    assert "next_retry_at" not in task.metadata
    assert tasks_by_id["retry-ready-task"].retry_count == 5
    assert len(scheduler.persisted) == 2
    assert _recover_scheduled_task_retries(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 11, 15, 0, 0, tzinfo=datetime.timezone.utc),
    ) == 0


@pytest.mark.parametrize("retry_count", [1, 5])
def test_recover_scheduled_task_retries_preserves_future_delay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    retry_count: int,
) -> None:
    retry_path = tmp_path / "future-task.json"
    _write_history(
        retry_path,
        {
            "task_id": "future-task",
            "task_type": DataUpdateTaskType.STOCK_PRICE.value,
            "priority": TaskPriority.NORMAL.value,
            "status": "pending",
            "created_at": "2026-11-14T01:00:00Z",
            "retry_count": retry_count,
            "max_retries": 5,
            "metadata": {
                "retry_scheduled": True,
                "next_retry_at": "2026-11-15T00:10:00Z",
            },
        },
    )
    scheduler = _RetryRecoverySchedulerStub()
    timers: list[tuple[float, object, list[object]]] = []

    class _Timer:
        def __init__(self, delay: float, callback: object, args: list[object]) -> None:
            timers.append((delay, callback, args))

        def start(self) -> None:
            return None

    monkeypatch.setattr(scheduler_main.threading, "Timer", _Timer)

    recovered = _recover_scheduled_task_retries(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 11, 15, 0, 0, tzinfo=datetime.timezone.utc),
    )

    assert recovered == 1
    assert timers and timers[0][0] == 600.0
    queued_retry = timers[0][2][1]
    assert isinstance(queued_retry, DataUpdateTask)
    assert queued_retry.task_id == "future-task"
    assert queued_retry.retry_count == retry_count
    assert not any(scheduler.task_queues.values())


@pytest.mark.parametrize("suffix", ["", "_startup_recovery"])
@pytest.mark.parametrize("delay_seconds", [0, 600])
def test_startup_reattaches_daily_downstream_before_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str, delay_seconds: int,
) -> None:
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig, runner

    workflow_id = f"daily_workflow_20261123{suffix}"
    collection_id = f"{workflow_id}_data_collection"
    facts_id = f"{workflow_id}_market_env_daily_facts"
    now = datetime.datetime(2026, 11, 23, 11, 40, tzinfo=datetime.timezone.utc)
    local_now = now.astimezone(scheduler_main.ZoneInfo("Asia/Shanghai"))
    history_path = tmp_path / f"{collection_id}.json"
    _write_history(history_path, {
        "task_id": collection_id,
        "task_type": DataUpdateTaskType.STOCK_PRICE.value,
        "priority": TaskPriority.HIGH.value,
        "status": "pending",
        "created_at": "2026-11-23T09:30:00Z",
        "retry_count": 3,
        "max_retries": 5,
        "depends_on": [],
        "dependent_tasks": [facts_id],
        "metadata": {
            "workflow_id": workflow_id,
            "date": "2026-11-23",
            "download_mode": "daily",
            "data_types": ["ths_daily"],
            "force_download": True,
            "retry_scheduled": True,
            "next_retry_at": (now + datetime.timedelta(seconds=delay_seconds)).isoformat(),
        },
    })
    timers: list[tuple[float, object, list[object]]] = []

    class CapturedTimer:
        def __init__(self, delay: float, callback: object, args: list[object]) -> None:
            timers.append((delay, callback, args))

        def start(self) -> None:
            pass

    monkeypatch.setattr(scheduler_main.threading, "Timer", CapturedTimer)
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(tmp_path)))
    assert _recover_scheduled_task_retries(scheduler=scheduler, history_dir=tmp_path, now=now) == 1
    assert _recover_scheduled_task_retries(scheduler=scheduler, history_dir=tmp_path, now=now) == 0
    _recover_missed_daily_workflow(scheduler=scheduler, history_dir=tmp_path, now=local_now)
    assert len(scheduler.pending_workflow_tasks) == 8
    assert scheduler.pending_workflow_tasks[f"{workflow_id}_trader_plan_export"].metadata["plan_generation"] == {
        "mode": "generate_if_missing",
    }
    queue = scheduler.task_queues[TaskPriority.HIGH]
    if delay_seconds:
        assert not queue
        [(delay, callback, args)] = timers
        assert delay == delay_seconds and callable(callback)
        callback(*args)
    else:
        assert not timers
    collection, = queue
    assert collection.task_id == collection_id and collection.retry_count == 3
    assert collection.metadata["data_types"] == ["ths_daily"]
    assert collection.metadata["force_download"] is True
    queue.clear()
    collection.status = TaskStatus.COMPLETED
    scheduler.completed_tasks[collection_id] = collection
    runner._process_dependent_tasks(scheduler, collection)
    runner._process_dependent_tasks(scheduler, collection)
    assert [task.task_id for task in queue] == [facts_id]
    assert list(tmp_path.glob("*.json")) == [history_path]


def test_recover_missed_daily_workflow_is_idempotent_after_1730(tmp_path: Path) -> None:
    scheduler = _DailyWorkflowSchedulerStub()
    created = _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 21, 39),
    )
    assert created == "daily_workflow_20260902_startup_recovery"
    assert scheduler.created == [
        {
            "as_of_date": "2026-09-02",
            "workflow_id": "daily_workflow_20260902_startup_recovery",
        }
    ]
    (tmp_path / "recovery.json").write_text(
        json.dumps(
            {
                "status": "pending",
                "task_id": "daily_workflow_20260902_startup_recovery_data_collection",
                "metadata": {"workflow_id": "daily_workflow_20260902_startup_recovery"},
            }
        ),
        encoding="utf-8",
    )
    scheduler.pending_workflow_tasks["task-1"] = type(
        "Task",
        (),
        {"metadata": {"workflow_id": "daily_workflow_20260902_startup_recovery"}},
    )()
    assert _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 22, 0),
    ) is None
    assert len(scheduler.created) == 1


def test_recover_missed_daily_workflow_rebuilds_same_id_after_restart_without_active_tasks(
    tmp_path: Path,
) -> None:
    scheduler = _DailyWorkflowSchedulerStub()
    recovery_id = "daily_workflow_20260902_startup_recovery"
    (tmp_path / "recovery.json").write_text(
        json.dumps(
            {
                "status": "failed",
                "task_id": f"{recovery_id}_selection",
                "metadata": {"workflow_id": recovery_id},
            }
        ),
        encoding="utf-8",
    )

    created = _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 22, 0),
    )

    assert created == recovery_id
    assert scheduler.created == [
        {"as_of_date": "2026-09-02", "workflow_id": recovery_id}
    ]


@pytest.mark.parametrize("inputs_ready", [True, False])
@pytest.mark.parametrize("suffix", ["", "_startup_recovery"])
def test_startup_reuses_completed_collection_only_when_same_day_inputs_are_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs_ready: bool, suffix: str,
) -> None:
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig, runner

    monkeypatch.chdir(tmp_path)
    history = tmp_path / "history"
    config = DataUpdateSchedulerConfig(history_dir=str(history))
    producer = DataUpdateScheduler(config=config)
    day = "2026-09-02"
    normal_workflow_id = "daily_workflow_20260902"
    recovery_workflow_id = f"{normal_workflow_id}_startup_recovery"
    workflow_id = producer.create_daily_workflow(as_of_date=day, workflow_id=normal_workflow_id + suffix)
    collection, = runner.get_runnable_tasks(producer)
    collection.status = TaskStatus.COMPLETED
    collection.started_at = collection.completed_at = datetime.datetime(2026, 9, 2, 18)
    collection.metadata["data_collection"] = {"success": True, "date": day}
    producer.persist_task_history(collection)
    receipt = history / f"{collection.task_id}.json"
    original = receipt.read_bytes()

    recovered = DataUpdateScheduler(config=config)
    sync_calls: list[tuple[str, str]] = []

    def track_sync(*, task: DataUpdateTask, today: str) -> dict[str, object]:
        sync_calls.append((task.task_id, today))
        return {}

    monkeypatch.setattr(scheduler_main, "_daily_collection_inputs_still_ready", lambda day: inputs_ready)
    monkeypatch.setattr(recovered, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update", track_sync)
    now = datetime.datetime(2026, 9, 2, 20)
    result = _recover_missed_daily_workflow(scheduler=recovered, history_dir=history, now=now)
    _recover_missed_daily_workflow(scheduler=recovered, history_dir=history, now=now)
    if inputs_ready or not suffix:
        assert receipt.read_bytes() == original
    if inputs_ready:
        assert result == workflow_id
        assert collection.task_id in recovered.completed_tasks
        assert sync_calls == [(collection.task_id, day)]
        expected = f"{workflow_id}_market_env_daily_facts"
    else:
        assert result == recovery_workflow_id
        assert not sync_calls
        expected = f"{result}_data_collection"
    assert [task.task_id for task in runner.get_runnable_tasks(recovered)] == [expected]


@pytest.mark.parametrize(
    ("delay_seconds", "snapshot_date"),
    [(0, "2026-09-02"), (1200, "2026-09-02"), (1200, "2026-09-01")],
)
def test_startup_reattaches_daily_plan_export_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delay_seconds: int, snapshot_date: str,
) -> None:
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig, runner

    monkeypatch.chdir(tmp_path)
    history = tmp_path / "history"
    config = DataUpdateSchedulerConfig(history_dir=str(history))
    producer = DataUpdateScheduler(config=config)
    day = "2026-09-02"
    now = datetime.datetime.fromisoformat(f"{day}T20:00:00+08:00")
    workflow = producer.create_daily_workflow(as_of_date=day)
    export_id = f"{workflow}_trader_plan_export"
    snapshot = tmp_path / "selection_history.json"
    _write_history(snapshot, {"as_of_date": snapshot_date})

    export: DataUpdateTask | None = None
    while export is None:
        runnable = runner.get_runnable_tasks(producer)
        assert runnable
        for task in runnable:
            if task.task_id == export_id:
                export = task
                continue
            if task.task_id.endswith("_data_collection"):
                task.metadata["data_collection"] = {"success": True, "date": day}
            if task.task_id.endswith("_selection"):
                task.metadata.update(
                    as_of_date_effective=day, stock_selection_snapshot_paths={"runtime_history": str(snapshot)},
                )
            task.status = TaskStatus.COMPLETED
            task.started_at = task.completed_at = now
            producer.completed_tasks[task.task_id] = task
            producer.persist_task_history(task)
            runner._process_dependent_tasks(producer, task)

    export.retry_count = 1
    export.metadata.update(
        retry_scheduled=True, next_retry_at=(now + datetime.timedelta(seconds=delay_seconds)).isoformat(),
        plan_generation={"mode": "force_regenerate"},
    )
    producer.persist_task_history(export)
    recovered = DataUpdateScheduler(config=config)
    timers: list[threading.Timer] = []
    monkeypatch.setattr(scheduler_main, "_daily_collection_inputs_still_ready", lambda day: True)
    monkeypatch.setattr(recovered, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update", lambda **_: {})
    monkeypatch.setattr(threading.Timer, "start", lambda timer: timers.append(timer))

    good_snapshot = snapshot_date == day
    assert _recover_scheduled_task_retries(scheduler=recovered, history_dir=history, now=now) == int(good_snapshot)
    resumed = _recover_missed_daily_workflow(scheduler=recovered, history_dir=history, now=now)
    assert _recover_scheduled_task_retries(scheduler=recovered, history_dir=history, now=now) == 0
    if not good_snapshot:
        assert resumed == f"{workflow}_startup_recovery"
        assert not timers
        assert [task.task_id for task in runner.get_runnable_tasks(recovered)] == [f"{resumed}_data_collection"]
        return
    assert resumed == workflow
    if delay_seconds:
        assert not runner.get_runnable_tasks(recovered)
        waiting_export = recovered.pending_workflow_tasks[export_id]
        timer, = timers
        assert timer.interval == delay_seconds
        timer.function(*timer.args, **timer.kwargs)
        assert sum(task is waiting_export for queue in recovered.task_queues.values() for task in queue) == 1
    else:
        assert not timers
    retried, = runner.get_runnable_tasks(recovered)
    assert retried.task_id == export_id and retried.retry_count == 1
    assert retried.metadata["plan_generation"] == {"mode": "generate_if_missing"}
    assert export_id not in recovered.pending_workflow_tasks
    retried.status = TaskStatus.COMPLETED
    recovered.completed_tasks[export_id] = retried
    runner._process_dependent_tasks(recovered, retried)
    runner._process_dependent_tasks(recovered, retried)
    assert {item.task_id for item in runner.get_runnable_tasks(recovered)} == {
        f"{workflow}_trading_plan_briefing", f"{workflow}_d1d2_evidence_check",
    }


@pytest.mark.parametrize(
    ("suffix", "delay_seconds", "facts_only"),
    [("", 0, True), ("", 1200, True), ("_startup_recovery", 1200, True), ("", 0, False)],
)
def test_startup_reattaches_only_daily_market_env_facts_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str, delay_seconds: int, facts_only: bool,
) -> None:
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig, runner

    monkeypatch.chdir(tmp_path)
    config = DataUpdateSchedulerConfig(history_dir=str(tmp_path))
    producer = DataUpdateScheduler(config=config)
    day = "2026-09-02"
    now = datetime.datetime.fromisoformat(f"{day}T20:00:00+08:00")
    workflow = producer.create_daily_workflow(as_of_date=day, workflow_id=f"daily_workflow_20260902{suffix}")
    collection, = runner.get_runnable_tasks(producer)
    collection.status = TaskStatus.COMPLETED
    collection.started_at = collection.completed_at = now
    collection.metadata["data_collection"] = {"success": True, "date": day}
    producer.completed_tasks[collection.task_id] = collection
    producer.persist_task_history(collection)
    runner._process_dependent_tasks(producer, collection)
    facts, = runner.get_runnable_tasks(producer)
    facts.retry_count = 1
    facts.metadata.update(
        facts_refresh_only=facts_only, retry_scheduled=True,
        next_retry_at=(now + datetime.timedelta(seconds=delay_seconds)).isoformat(),
    )
    producer.persist_task_history(facts)

    recovered = DataUpdateScheduler(config=config)
    timers: list[threading.Timer] = []
    monkeypatch.setattr(scheduler_main, "_daily_collection_inputs_still_ready", lambda _: True)
    monkeypatch.setattr(recovered, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update", lambda **_: {})
    monkeypatch.setattr(threading.Timer, "start", lambda timer: timers.append(timer))
    assert _recover_scheduled_task_retries(scheduler=recovered, history_dir=tmp_path, now=now) == int(facts_only)
    resumed = _recover_missed_daily_workflow(scheduler=recovered, history_dir=tmp_path, now=now)
    if not facts_only:
        assert not timers
        fallback, = runner.get_runnable_tasks(recovered)
        assert fallback.task_id == "daily_workflow_20260902_startup_recovery_data_collection"
        return

    assert resumed in (None, workflow)
    assert collection.task_id in recovered.completed_tasks
    assert _recover_scheduled_task_retries(scheduler=recovered, history_dir=tmp_path, now=now) == 0
    if delay_seconds:
        assert not runner.get_runnable_tasks(recovered)
        timer, = timers
        assert timer.interval == delay_seconds
        timer.function(*timer.args, **timer.kwargs)
    else:
        assert not timers
    retried, = runner.get_runnable_tasks(recovered)
    assert (retried.task_id, retried.retry_count) == (facts.task_id, facts.retry_count)
    retried.status = TaskStatus.COMPLETED
    recovered.completed_tasks[retried.task_id] = retried
    runner._process_dependent_tasks(recovered, retried)
    runner._process_dependent_tasks(recovered, retried)
    assert {task.task_id for task in runner.get_runnable_tasks(recovered)} == {
        f"{workflow}_stock_pool", f"{workflow}_market_env_regime_similarity",
    }


@pytest.mark.parametrize(
    ("sync_finished", "volume_published"),
    [(False, False), (True, False), (True, True)],
)
def test_startup_finishes_snapshot_sync_after_recovered_plan_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sync_finished: bool, volume_published: bool,
) -> None:
    from zservices.data import trad_data_snapshot_runtime as snapshot
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig, runner

    monkeypatch.chdir(tmp_path)
    history = tmp_path / "history"
    config = DataUpdateSchedulerConfig(history_dir=str(history))
    day = "2026-09-02"
    workflow_id = "daily_workflow_20260902_startup_recovery"
    producer = DataUpdateScheduler(config=config)
    producer.create_daily_workflow(as_of_date=day, workflow_id=workflow_id)
    collection, = runner.get_runnable_tasks(producer)
    collection.status = TaskStatus.COMPLETED
    collection.started_at = collection.completed_at = datetime.datetime(2026, 9, 2, 18)
    collection.metadata["data_collection"] = {"success": True, "date": day}
    if sync_finished:
        collection.metadata["trad_data_snapshot_sync"] = {"status": "ready", "required_end_date": day}
    producer.persist_task_history(collection)
    export_id = f"{workflow_id}_trader_plan_export"
    _write_history(history / f"{export_id}.json", {
        "task_id": export_id,
        "task_type": "trader_plan_export",
        "status": "completed",
        "metadata": {"workflow_id": workflow_id, "as_of_date": day},
    })
    before = {path.name: path.read_bytes() for path in history.glob("*.json")}

    volume = tmp_path / "snapshot"
    volume.mkdir()
    monkeypatch.setattr(snapshot, "SNAPSHOT_UNIFIED_ROOT", volume)
    monkeypatch.setattr(
        snapshot, "build_snapshot_status",
        lambda **_: {"snapshot_ready": True, "required_end_ymd": "20260902"},
    )
    if volume_published:
        _write_history(volume / snapshot.SNAPSHOT_GENERATION_MARKER_NAME, {
            "schema_version": "trad_data_snapshot_generation_v1",
            "status": "ready",
            "required_end_ymd": "20260902",
            "generation_id": "current-generation",
        })

    recovered = DataUpdateScheduler(config=config)
    sync_calls: list[tuple[str, str]] = []

    def track_sync(*, task: DataUpdateTask, today: str) -> None:
        sync_calls.append((task.task_id, today))

    monkeypatch.setattr(scheduler_main, "_daily_collection_inputs_still_ready", lambda day: True)
    monkeypatch.setattr(recovered, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update", track_sync)
    now = datetime.datetime(2026, 9, 2, 20)
    for _ in range(2):
        assert _recover_missed_daily_workflow(scheduler=recovered, history_dir=history, now=now) is None
    assert sync_calls == ([] if volume_published else [(collection.task_id, day)])
    assert not recovered.pending_workflow_tasks
    assert not runner.get_runnable_tasks(recovered)
    assert before == {path.name: path.read_bytes() for path in history.glob("*.json")}


@pytest.mark.parametrize("export_as_of_date", ["2026-09-02", "2026-09-01", None])
def test_recover_missed_daily_workflow_requires_same_day_completed_export(
    tmp_path: Path, export_as_of_date: str | None,
) -> None:
    scheduler = _DailyWorkflowSchedulerStub()
    assert _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 17, 29),
    ) is None
    workflow_id = "daily_workflow_20260902_173000"
    task_id = f"{workflow_id}_trader_plan_export"
    metadata = {"workflow_id": workflow_id}
    if export_as_of_date is not None:
        metadata["as_of_date"] = export_as_of_date
    (tmp_path / f"{task_id}.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "task_id": task_id,
                "task_type": "trader_plan_export",
                "metadata": metadata,
            }
        ),
        encoding="utf-8",
    )
    created = _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 18, 0),
    )
    if export_as_of_date == "2026-09-02":
        assert created is None
        assert scheduler.created == []
    else:
        assert created == "daily_workflow_20260902_startup_recovery"
        assert scheduler.created == [{"as_of_date": "2026-09-02", "workflow_id": created}]


def test_recover_missed_trading_calendar_update_is_idempotent_and_uses_existing_handler(
    tmp_path: Path,
) -> None:
    scheduler = _CalendarRecoverySchedulerStub()
    calendar_path = tmp_path / "trading_calendar.csv"
    calendar_path.write_text("cal_date,is_open\n20260924,1\n", encoding="utf-8")

    created = _recover_missed_trading_calendar_update(
        scheduler=scheduler,
        history_dir=tmp_path / "history",
        calendar_path=calendar_path,
        now=datetime.datetime(2026, 9, 28, 4, 19),
    )

    assert created == "calendar-recovery-task"
    assert len(scheduler.created) == 1
    metadata = scheduler.created[0]["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["startup_recovery_kind"] == "trading_calendar"
    assert metadata["calendar_latest_before"] == "20260924"

    (tmp_path / "history").mkdir()
    (tmp_path / "history" / "recovery.json").write_text(
        json.dumps({"metadata": dict(metadata)}),
        encoding="utf-8",
    )
    assert _recover_missed_trading_calendar_update(
        scheduler=scheduler,
        history_dir=tmp_path / "history",
        calendar_path=calendar_path,
        now=datetime.datetime(2026, 9, 28, 5, 0),
    ) is None
    assert len(scheduler.created) == 1


def test_recover_missed_trading_calendar_update_does_not_infer_before_sunday_slot(
    tmp_path: Path,
) -> None:
    scheduler = _CalendarRecoverySchedulerStub()
    calendar_path = tmp_path / "trading_calendar.csv"
    calendar_path.write_text("cal_date,is_open\n20260924,1\n", encoding="utf-8")

    assert _recover_missed_trading_calendar_update(
        scheduler=scheduler,
        history_dir=tmp_path / "history",
        calendar_path=calendar_path,
        now=datetime.datetime(2026, 9, 27, 3, 49),
    ) is None
    assert scheduler.created == []


def test_scheduler_heartbeat_marks_source_drift_as_reload_required(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "scheduler_source"
    source_root.mkdir()
    source_file = source_root / "worker.py"
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    loaded_fingerprint, _ = _scheduler_source_fingerprint(source_root=source_root)

    runtime_root = tmp_path / "runtime_data" / "background_services"
    source_file.write_text("VALUE = 2\n", encoding="utf-8")
    _write_scheduler_heartbeat(
        started_at_utc="2026-08-06T00:00:00+00:00",
        boot_id="boot-test",
        loaded_source_fingerprint=loaded_fingerprint,
        source_root=source_root,
        heartbeat_root=runtime_root,
    )

    payload = json.loads((runtime_root / "scheduler.json").read_text(encoding="utf-8"))
    assert payload["status"] == "reload_required"
    assert payload["reload_required"] is True
    assert payload["observed_source_root"] == str(source_root)
    assert payload["loaded_source_fingerprint"] != payload["current_source_fingerprint"]


def test_scheduler_heartbeat_fingerprints_complete_release_tree(
    tmp_path: Path,
) -> None:
    formal_root = tmp_path / "formal_release"
    workspace_root = tmp_path / "workspace"
    (formal_root / "zservices" / "jobs").mkdir(parents=True)
    (formal_root / "zservices" / "data").mkdir(parents=True)
    (workspace_root / "zservices" / "jobs").mkdir(parents=True)
    (workspace_root / "zservices" / "data").mkdir(parents=True)
    for root in (formal_root, workspace_root):
        (root / "zservices" / "jobs" / "worker.py").write_text(
            "VALUE = 1\n",
            encoding="utf-8",
        )
        (root / "zservices" / "data" / "worker.py").write_text(
            "VALUE = 1\n",
            encoding="utf-8",
        )

    loaded_fingerprint, loaded_count = _scheduler_source_fingerprint(source_root=formal_root)
    assert loaded_count == 2

    (workspace_root / "zservices" / "data" / "worker.py").write_text(
        "VALUE = 2\n",
        encoding="utf-8",
    )
    runtime_root = tmp_path / "runtime_data" / "background_services"
    _write_scheduler_heartbeat(
        started_at_utc="2026-10-12T00:00:00+00:00",
        boot_id="boot-tree-test",
        loaded_source_fingerprint=loaded_fingerprint,
        source_root=workspace_root,
        heartbeat_root=runtime_root,
    )

    payload = json.loads((runtime_root / "scheduler.json").read_text(encoding="utf-8"))
    assert payload["status"] == "reload_required"
    assert payload["reload_required"] is True
    assert payload["source_file_count"] == 2
    assert payload["source_fingerprint_algorithm"] == "python_release_tree_content_sha256_v7"


@pytest.mark.parametrize("change", ["add", "modify", "delete"])
def test_scheduler_heartbeat_ignores_non_runtime_trees_but_detects_source_changes(
    tmp_path: Path, change: str,
) -> None:
    source_root = tmp_path / "source"
    source_root.mkdir()
    source_file = source_root / "worker.py"
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    loaded_fingerprint, _ = _scheduler_source_fingerprint(source_root=source_root)
    for relative in (
        "runtime_data/research",
        "ai_trading/runtime/inbox",
        "ai_trading/test/provider-probe/codex_home/skills/scripts",
        "tmp",
        "temp",
        "backups/retired",
        "reports/generated",
        ".git/local",
        "tests",
        "__pycache__",
    ):
        artifact_root = source_root / relative
        artifact_root.mkdir(parents=True)
        (artifact_root / "runner.py").write_text("VALUE = 2\n", encoding="utf-8")
    assert _scheduler_source_fingerprint(source_root=source_root) == (loaded_fingerprint, 1)
    runtime_root = tmp_path / "heartbeat"
    for _ in range(2):
        _write_scheduler_heartbeat(
            started_at_utc="2026-10-12T02:10:01+00:00",
            boot_id="boot-generated-state-test",
            loaded_source_fingerprint=loaded_fingerprint,
            source_root=source_root,
            heartbeat_root=runtime_root,
        )
        payload = json.loads((runtime_root / "scheduler.json").read_text(encoding="utf-8"))
        assert payload["status"] == "running"
        assert payload["reload_required"] is False

    if change == "add":
        (source_root / "ai_trading" / "new_worker.py").write_text("VALUE = 2\n", encoding="utf-8")
    elif change == "modify":
        source_file.write_text("VALUE = 2\n", encoding="utf-8")
    else:
        source_file.unlink()
    _write_scheduler_heartbeat(
        started_at_utc="2026-10-12T02:10:01+00:00",
        boot_id="boot-generated-state-test",
        loaded_source_fingerprint=loaded_fingerprint,
        source_root=source_root,
        heartbeat_root=runtime_root,
    )
    payload = json.loads((runtime_root / "scheduler.json").read_text(encoding="utf-8"))
    assert payload["reload_required"] is True


def test_scheduler_import_contract_accepts_required_symbols(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Module:
        def __getattr__(self, name: str) -> object:
            return lambda: None

    monkeypatch.setattr(scheduler_main.importlib, "import_module", lambda _name: _Module())
    scheduler_main._validate_scheduler_import_contract()


def test_scheduler_import_contract_fails_closed_on_import_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise(_name: str) -> object:
        raise ImportError("stale module")

    monkeypatch.setattr(scheduler_main.importlib, "import_module", _raise)
    with pytest.raises(RuntimeError, match="scheduler_import_contract_failed"):
        scheduler_main._validate_scheduler_import_contract()


def test_startup_reuses_collection_only_with_complete_limit_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data import stock_behavior_runtime
    from zservices.preflight import raw_snapshot_coverage_audit_service as audit

    day = "2026-09-02"
    ymd = "20260902"
    monkeypatch.chdir(tmp_path)
    calendar = tmp_path / audit.CALENDAR_SSOT_DEFAULT
    calendar.parent.mkdir(parents=True)
    calendar.write_text(f"cal_date,is_open\n{ymd},1\n", encoding="utf-8")
    stock = tmp_path / "trad_data/unified/raw/stock/stock_daily/daily" / f"{ymd}_stock_daily.csv"
    limit = tmp_path / "trad_data/unified/raw/stock/stk_limit/daily" / f"{ymd}_stk_limit.csv"
    stock.parent.mkdir(parents=True)
    limit.parent.mkdir(parents=True)
    stock.write_text(f"trade_date,symbol\n{ymd},000001.SZ\n{ymd},920001.BJ\n", encoding="utf-8")
    monkeypatch.setattr(
        audit, "DATASETS_DEFAULT",
        [spec for spec in audit.DATASETS_DEFAULT if spec.key in {"stock_daily_snapshot", "stk_limit_snapshot"}],
    )
    monkeypatch.setattr(stock_behavior_runtime, "ensure_stock_behavior_ready", lambda **_kwargs: {"success": True})

    partial = f"date,symbol,up_limit,down_limit\n{ymd},000001.SZ,11,9\n"
    limit.write_text(partial, encoding="utf-8")
    assert scheduler_main._daily_collection_inputs_still_ready(day) is False
    assert limit.read_text(encoding="utf-8") == partial

    complete = partial + f"{ymd},920001.BJ,100000,0\n"
    limit.write_text(complete, encoding="utf-8")
    assert scheduler_main._daily_collection_inputs_still_ready(day) is True
    assert limit.read_text(encoding="utf-8") == complete


def test_startup_validates_exact_day_suspend_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data import stock_behavior_runtime
    from zservices.preflight import raw_snapshot_coverage_audit_service as audit

    day = "2026-09-02"
    ymd = "20260902"
    monkeypatch.chdir(tmp_path)
    calendar = tmp_path / audit.CALENDAR_SSOT_DEFAULT
    calendar.parent.mkdir(parents=True)
    calendar.write_text(f"cal_date,is_open\n{ymd},1\n", encoding="utf-8")
    spec = next(spec for spec in audit.DATASETS_DEFAULT if spec.key == "suspend_snapshot")
    monkeypatch.setattr(audit, "DATASETS_DEFAULT", [spec])
    monkeypatch.setattr(stock_behavior_runtime, "ensure_stock_behavior_ready", lambda **_kwargs: {"success": True})
    path = tmp_path / spec.rel_dir / f"{ymd}_suspend.csv"
    path.parent.mkdir(parents=True)

    wrong_day = "symbol,date\n000001.SZ,20260901\n"
    path.write_text(wrong_day, encoding="utf-8")
    assert scheduler_main._daily_collection_inputs_still_ready(day) is False
    assert path.read_text(encoding="utf-8") == wrong_day

    path.write_text(f"symbol,date\n000001.SZ,{ymd}\n", encoding="utf-8")
    assert scheduler_main._daily_collection_inputs_still_ready(day) is True

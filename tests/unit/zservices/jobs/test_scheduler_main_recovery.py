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
            "retry_count": 2,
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
    assert tasks_by_id["retry-ready-task"].retry_count == 2
    assert len(scheduler.persisted) == 2
    assert _recover_scheduled_task_retries(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 11, 15, 0, 0, tzinfo=datetime.timezone.utc),
    ) == 0


def test_recover_scheduled_task_retries_preserves_future_delay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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
            "retry_count": 1,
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
    assert not any(scheduler.task_queues.values())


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


def test_recover_missed_daily_workflow_skips_before_slot_and_after_completed_export(
    tmp_path: Path,
) -> None:
    scheduler = _DailyWorkflowSchedulerStub()
    assert _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 17, 29),
    ) is None
    (tmp_path / "export.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "task_id": "daily_workflow_20260902_173000_trader_plan_export",
                "metadata": {"workflow_id": "daily_workflow_20260902_173000"},
            }
        ),
        encoding="utf-8",
    )
    assert _recover_missed_daily_workflow(
        scheduler=scheduler,  # type: ignore[arg-type]
        history_dir=tmp_path,
        now=datetime.datetime(2026, 9, 2, 18, 0),
    ) is None
    assert scheduler.created == []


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
    assert payload["source_fingerprint_algorithm"] == "python_release_tree_content_sha256_v6"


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

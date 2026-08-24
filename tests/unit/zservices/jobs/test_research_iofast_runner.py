"""
文件路径：tests/unit/zservices/jobs/test_research_iofast_runner.py
文件名：test_research_iofast_runner.py
文件职责：验证 research_iofast 显式 runner 的幂等、租约恢复与退避状态机。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler import (
    research_iofast_runner,
    runner as scheduler_runner,
    scheduler_task_state_service as state_service_module,
)
from zservices.jobs.data_update_scheduler.research_iofast_runner import ResearchJobStore, run_research_job_once
from zservices.jobs.data_update_scheduler.scheduler_task_state_service import SchedulerTaskStateService
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _research_task(task_id: str = "research-task") -> DataUpdateTask:
    return DataUpdateTask(
        task_id=task_id,
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={
            "execution_lane": "research_iofast",
            "preferred_container": "scheduler_iofast",
            "months": 18,
        },
    )


def _fair25d_research_task(task_id: str = "fair25d-research-task") -> DataUpdateTask:
    return DataUpdateTask(
        task_id=task_id,
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={
            "execution_lane": "research_iofast",
            "preferred_container": "scheduler_iofast",
            "schedule_job_id": "trading_plan_fair25d_baseline_refresh",
        },
    )


def test_research_job_store_dedupes_semantically_identical_tasks(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")

    first = store.submit(_research_task("first"))
    second = store.submit(_research_task("second"))

    assert first["created"] is True
    assert second == {
        "job_id": "first",
        "created": False,
        "status": "ready",
        "idempotency_key": first["idempotency_key"],
    }
    assert len(list((tmp_path / "jobs").glob("*.json"))) == 1


def test_research_job_store_force_rerun_is_idempotent_per_request(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    first_task = _research_task("first")
    first_task.metadata.update({"force_rerun": True, "request_id": "request-a"})
    second_task = _research_task("second")
    second_task.metadata.update({"force_rerun": True, "request_id": "request-b"})

    first = store.submit(first_task)
    second = store.submit(second_task)
    repeated_second = store.submit(second_task)

    assert first["created"] is True
    assert second["created"] is True
    assert second["job_id"] == "second"
    assert repeated_second == {
        "job_id": "second",
        "created": False,
        "status": "ready",
        "idempotency_key": second["idempotency_key"],
    }
    assert len(list((tmp_path / "jobs").glob("*.json"))) == 2


def test_research_job_store_recovers_expired_lease_and_applies_retry_backoff(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    submitted = store.submit(_research_task())
    started = datetime(2026, 7, 16, 3, 0, tzinfo=timezone.utc)

    first_claim = store.claim(job_id="research-task", runner_id="runner-a", now=started)
    assert first_claim and first_claim["attempt_count"] == 1

    recovered = store.claim(job_id="research-task", runner_id="runner-b", now=started + timedelta(hours=7))
    assert recovered and recovered["attempt_count"] == 2
    task = _research_task()
    task.status = TaskStatus.FAILED
    task.error_message = "temporary_io_error"
    task.metadata["research_retryable_failure"] = True
    result = store.finish(job_id="research-task", task=task, now=started + timedelta(hours=7))

    assert result["status"] == "retry_wait"
    assert result["next_attempt_at_utc"] == "2026-07-16T10:15:00Z"
    assert store.next_claimable_job_id(now=started + timedelta(hours=7, minutes=14)) is None
    assert store.next_claimable_job_id(now=started + timedelta(hours=7, minutes=15)) == submitted["job_id"]


class _Logger:
    def info(self, *_args: object, **_kwargs: object) -> None:
        return None

    def warning(self, *_args: object, **_kwargs: object) -> None:
        return None

    def error(self, *_args: object, **_kwargs: object) -> None:
        return None


class _StateHost:
    def __init__(self, history_dir: Path) -> None:
        self.logger = _Logger()
        self.lock = Lock()
        self.config = SimpleNamespace(history_dir=str(history_dir), history_retention_days=7)
        self.scheduler_boot_id = "boot-test"
        self.scheduler_started_at_utc = "2026-07-16T03:00:00Z"
        self.task_queues: object = {}
        self.running_tasks: object = {}
        self.completed_tasks: object = {}
        self.pending_workflow_tasks: object = {}


def test_scheduler_state_creates_research_job_without_formal_queue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    store = ResearchJobStore(root=tmp_path / "research_jobs")
    monkeypatch.setattr(state_service_module, "ResearchJobStore", lambda: store)
    host = _StateHost(history_dir)
    service = SchedulerTaskStateService(host=host)  # type: ignore[arg-type]
    service.initialize_state()

    job_id = service.create_task(
        DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={"execution_lane": "research_iofast", "months": 18},
    )

    assert job_id
    assert all(not queue for queue in host.task_queues.values())  # type: ignore[attr-defined]
    assert store.next_claimable_job_id() == job_id
    assert len(list(history_dir.glob("*.json"))) == 1


class _RunnerScheduler:
    TaskStatus = TaskStatus

    def __init__(self, handled: list[str]) -> None:
        self.config = SimpleNamespace(enable_retry=True, retry_delay=0)
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}
        self.task_callbacks: dict[str, list[object]] = {"on_task_start": [], "on_task_complete": [], "on_task_fail": []}
        self.logger = _Logger()
        self.lock = Lock()
        self.executor = SimpleNamespace(shutdown=lambda **_kwargs: None)
        self._handlers = {DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL: lambda task, _context: handled.append(task.task_id)}

    def get_task_handler(self, task_type: DataUpdateTaskType):  # noqa: ANN201
        return self._handlers.get(task_type)

    def persist_task_history(self, _task: DataUpdateTask) -> None:
        return None


class _Fair25dRunnerScheduler(_RunnerScheduler):
    def __init__(self, result: dict[str, object]) -> None:
        super().__init__([])

        def _handle(task: DataUpdateTask, _context: object) -> None:
            task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(result)

        self._handlers[DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL] = _handle


def test_explicit_runner_executes_claimed_job_without_request_inbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_research_task())
    handled: list[str] = []
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)

    result = run_research_job_once(
        job_id="research-task",
        runner_id="runner-test",
        store=store,
        scheduler_factory=lambda: _RunnerScheduler(handled),
    )

    assert result == {"status": "succeeded", "job_id": "research-task"}
    assert handled == ["research-task"]
    assert store.next_claimable_job_id() is None


def test_explicit_runner_uses_composition_root_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_research_task())
    handled: list[str] = []
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    monkeypatch.setattr(
        research_iofast_runner,
        "_build_research_scheduler",
        lambda: _RunnerScheduler(handled),
    )

    result = run_research_job_once(
        job_id="research-task",
        runner_id="runner-test",
        store=store,
    )

    assert result == {"status": "succeeded", "job_id": "research-task"}
    assert handled == ["research-task"]


def test_explicit_runner_marks_failed_fair25d_business_result_as_failed_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_fair25d_research_task())
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)

    result = run_research_job_once(
        job_id="fair25d-research-task",
        runner_id="runner-test",
        store=store,
        scheduler_factory=lambda: _Fair25dRunnerScheduler(
            {
                "generated": False,
                "status": "error",
                "reason": "rebuild_all_plan_generation_errors",
            }
        ),
    )

    assert result == {"status": "failed", "job_id": "fair25d-research-task"}
    persisted = store._read("fair25d-research-task")
    assert persisted is not None
    persisted_task = persisted.get("task")
    assert isinstance(persisted_task, dict)
    assert persisted_task["error_message"] == ("fair25d_business_result_failed:rebuild_all_plan_generation_errors")


@pytest.mark.parametrize(
    "business_result",
    [
        {"generated": True, "status": "ok", "reason": ""},
        {
            "generated": False,
            "skipped": True,
            "reason": "research_current_incumbents_policy_raw_fair25d_current_enough",
        },
        {
            "generated": False,
            "skipped": True,
            "reason": "current_selector_prospective_window_insufficient",
        },
    ],
)
def test_explicit_runner_accepts_valid_or_expected_wait_fair25d_business_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    business_result: dict[str, object],
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_fair25d_research_task())
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)

    result = run_research_job_once(
        job_id="fair25d-research-task",
        runner_id="runner-test",
        store=store,
        scheduler_factory=lambda: _Fair25dRunnerScheduler(business_result),
    )

    assert result == {"status": "succeeded", "job_id": "fair25d-research-task"}

"""
文件路径：tests/unit/zservices/jobs/test_research_iofast_runner.py
文件名：test_research_iofast_runner.py
文件职责：验证 research_iofast 显式 runner 的幂等、租约恢复与退避状态机。
"""

from __future__ import annotations

import json
import multiprocessing as mp
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import pytest

from share.types import TaskStatus
from tools import run_research_iofast_runner as io_fast_cli
from tools.run_research_iofast_runner import (
    _run_oos_worker_with_continuations,
    _run_worker_with_deadline,
    _terminate_worker_process_group,
)
from zservices.jobs.data_update_scheduler import (
    research_iofast_runner,
    runner as scheduler_runner,
    scheduler_task_state_service as state_service_module,
)
from zservices.jobs.data_update_scheduler.research_iofast_runner import ResearchJobStore, run_research_job_once
from zservices.jobs.data_update_scheduler.scheduler_task_state_service import SchedulerTaskStateService
from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
    scheduler_training_mixin_trading_plan_offline_eval as offline_eval_module,
)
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


def _claim_in_process(
    root: str,
    runner_id: str,
    ready_barrier: object,
    result_queue: object,
) -> None:
    """Race two independent runner processes through the public claim path."""

    store = ResearchJobStore(root=Path(root))
    original_write = store._write

    def delayed_write(payload: dict[str, object]) -> None:
        time.sleep(0.2)
        original_write(payload)

    store._write = delayed_write  # type: ignore[method-assign]
    ready_barrier.wait(timeout=40)  # type: ignore[attr-defined]
    claimed = store.claim(job_id="research-task", runner_id=runner_id)
    result_queue.put({"runner_id": runner_id, "claimed": claimed is not None})  # type: ignore[attr-defined]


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


def test_research_job_store_lists_initial_and_rerun_by_request_id(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    first_task = _research_task("first")
    first_task.metadata.update({"force_rerun": True, "request_id": "request-a"})
    first = store.submit(first_task)

    rerun = store.rerun(job_id=str(first["job_id"]))
    jobs = store.list_jobs_for_request(request_id="request-a")

    assert rerun["created"] is True
    assert {str(job.get("job_id")) for job in jobs} == {
        str(first["job_id"]),
        str(rerun["job_id"]),
    }
    assert store.list_jobs_for_request(request_id=" ") == []


def test_scheduled_fair25d_supersedes_unclaimed_job_after_a_new_day(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    first_task = _fair25d_research_task("first")
    first_task.created_at = datetime(2026, 9, 24, 3, 5)
    next_task = _fair25d_research_task("next")
    next_task.created_at = datetime(2026, 9, 25, 3, 5)

    first = store.submit(first_task)
    refreshed = store.submit(next_task)
    assert refreshed["created"] is True
    assert refreshed["idempotency_key"] != first["idempotency_key"]
    assert store.submit(next_task)["created"] is False
    assert len(list((tmp_path / "jobs").glob("*.json"))) == 2
    stale = json.loads((tmp_path / "jobs" / "first.json").read_text(encoding="utf-8"))
    assert stale["status"] == "superseded"
    assert stale["superseded_by_job_id"] == "next"


def test_scheduled_fair25d_does_not_duplicate_an_active_lease_after_a_new_day(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    first_task = _fair25d_research_task("first")
    first_task.created_at = datetime(2026, 9, 24, 3, 5)
    next_task = _fair25d_research_task("next")
    next_task.created_at = datetime(2026, 9, 25, 3, 5)

    store.submit(first_task)
    store.claim(
        job_id="first",
        runner_id="runner-a",
        now=datetime(2026, 9, 24, 3, 5, tzinfo=timezone.utc),
    )
    pending = store.submit(next_task)
    assert pending["created"] is False
    assert pending["job_id"] == "first"


def test_explicit_fair25d_request_keeps_its_identity_separate_from_scheduled_job(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_fair25d_research_task("scheduled"))
    requested = _fair25d_research_task("requested")
    requested.metadata.update({"request_id": "request-a", "request_source": "manual", "as_of_date": "2026-09-24"})

    result = store.submit(requested)
    assert result["created"] is True
    assert result["job_id"] == "requested"
    assert store.submit(requested)["created"] is False


def test_explicit_fair25d_rerun_does_not_reuse_pending_scheduled_job(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    scheduled = _fair25d_research_task("scheduled")
    scheduled.metadata["research_worker_timeout"] = {"timed_out": True}
    scheduled.metadata["research_retryable_failure"] = False
    store.submit(scheduled)

    rerun = store.rerun(job_id="scheduled")
    assert rerun["created"] is True
    assert rerun["job_id"] != "scheduled"
    assert len(list((tmp_path / "jobs").glob("*.json"))) == 2
    original = store._read("scheduled")
    rerun_payload = store._read(str(rerun["job_id"]))
    assert original is not None and rerun_payload is not None
    original_task = original["task"]
    rerun_task = rerun_payload["task"]
    assert isinstance(original_task, dict) and isinstance(rerun_task, dict)
    assert original_task["metadata"]["research_run_id"] == "scheduled"
    assert rerun_task["metadata"]["research_run_id"] == "scheduled"
    assert "research_worker_timeout" not in rerun_task["metadata"]
    assert "research_retryable_failure" not in rerun_task["metadata"]


def test_research_oos_rerun_requires_explicit_timeout_continuation_authorization(
    tmp_path: Path,
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _research_task("oos")
    task.metadata.update(
        {
            "research_only_oos": True,
            "research_run_id": "run-oos",
            "allow_timeout_continuation": False,
        }
    )
    store.submit(task)
    claimed = store.claim(job_id="oos", runner_id="runner-a")
    assert claimed is not None
    store.fail_claim_after_worker_exit(
        job_id="oos",
        runner_id="runner-a",
        error_message="research_worker_hard_timeout:10s",
        timeout_seconds=10,
    )

    with pytest.raises(ValueError, match="not_authorized"):
        store.rerun(job_id="oos")


def test_research_oos_rerun_requires_hard_timeout_receipt(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _research_task("oos")
    task.metadata.update(
        {
            "research_only_oos": True,
            "research_run_id": "run-oos",
            "allow_timeout_continuation": True,
        }
    )
    store.submit(task)
    claimed = store.claim(job_id="oos", runner_id="runner-a")
    assert claimed is not None
    claimed_task = research_iofast_runner.task_from_research_job(claimed)
    claimed_task.status = TaskStatus.FAILED
    claimed_task.error_message = "worker_failed_without_timeout"
    store.finish(job_id="oos", task=claimed_task, runner_id="runner-a")

    with pytest.raises(ValueError, match="requires_timeout"):
        store.rerun(job_id="oos")


def test_research_oos_rerun_allows_authorized_hard_timeout(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _research_task("oos")
    task.metadata.update(
        {
            "research_only_oos": True,
            "research_run_id": "run-oos",
            "allow_timeout_continuation": True,
        }
    )
    store.submit(task)
    claimed = store.claim(job_id="oos", runner_id="runner-a")
    assert claimed is not None
    store.fail_claim_after_worker_exit(
        job_id="oos",
        runner_id="runner-a",
        error_message="research_worker_hard_timeout:10s",
        timeout_seconds=10,
    )

    rerun = store.rerun(job_id="oos")

    assert rerun["created"] is True
    assert rerun["job_id"] != "oos"


def test_stale_scheduled_fair25d_is_superseded_before_next_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Calendar:
        def get_trading_dates(self, _start: str, _end: str) -> list[str]:
            return ["2026-09-22", "2026-09-23", "2026-09-24", "2026-09-25"]

    monkeypatch.setattr(research_iofast_runner, "get_calendar_service", lambda: _Calendar())
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _fair25d_research_task("stale")
    task.created_at = datetime(2026, 9, 21, 3, 5)
    task.metadata["max_stale_trading_days"] = 3
    store.submit(task)

    assert store.next_claimable_job_id(now=datetime(2026, 9, 27, 1, tzinfo=timezone.utc)) is None
    payload = json.loads((tmp_path / "jobs" / "stale.json").read_text(encoding="utf-8"))
    assert payload["status"] == "superseded"
    assert payload["supersede_reason"] == "scheduled_fair25d_stale_beyond_max_trading_days"
    assert payload["stale_guard"]["trading_day_age"] == 4


def test_stale_scheduled_fair25d_direct_claim_is_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Calendar:
        def get_trading_dates(self, _start: str, _end: str) -> list[str]:
            return ["2026-09-22", "2026-09-23", "2026-09-24", "2026-09-25"]

    monkeypatch.setattr(research_iofast_runner, "get_calendar_service", lambda: _Calendar())
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _fair25d_research_task("stale")
    task.created_at = datetime(2026, 9, 21, 3, 5)
    task.metadata["max_stale_trading_days"] = 3
    store.submit(task)

    assert (
        store.claim(
            job_id="stale",
            runner_id="runner-a",
            now=datetime(2026, 9, 27, 1, tzinfo=timezone.utc),
        )
        is None
    )
    payload = json.loads((tmp_path / "jobs" / "stale.json").read_text(encoding="utf-8"))
    assert payload["status"] == "superseded"


def test_scheduled_fair25d_within_stale_limit_remains_claimable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Calendar:
        def get_trading_dates(self, _start: str, _end: str) -> list[str]:
            return ["2026-09-22", "2026-09-23", "2026-09-24"]

    monkeypatch.setattr(research_iofast_runner, "get_calendar_service", lambda: _Calendar())
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _fair25d_research_task("fresh")
    task.created_at = datetime(2026, 9, 21, 3, 5)
    task.metadata["max_stale_trading_days"] = 3
    store.submit(task)

    assert store.next_claimable_job_id(now=datetime(2026, 9, 27, 1, tzinfo=timezone.utc)) == "fresh"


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
    result = store.finish(
        job_id="research-task",
        task=task,
        runner_id="runner-b",
        now=started + timedelta(hours=7),
    )

    assert result["status"] == "retry_wait"
    assert result["next_attempt_at_utc"] == "2026-07-16T10:15:00Z"
    assert store.next_claimable_job_id(now=started + timedelta(hours=7, minutes=14)) is None
    assert store.next_claimable_job_id(now=started + timedelta(hours=7, minutes=15)) == submitted["job_id"]


def test_research_job_lease_outlasts_declared_multi_group_oos_timeout(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _research_task()
    task.metadata["task_timeout_seconds"] = 28_800
    store.submit(task)
    started = datetime(2026, 7, 16, 3, 0, tzinfo=timezone.utc)

    first_claim = store.claim(job_id="research-task", runner_id="runner-a", now=started)
    assert first_claim is not None
    assert first_claim["lease_expires_at_utc"] == "2026-07-16T11:15:00Z"

    recovered_too_early = store.claim(
        job_id="research-task",
        runner_id="runner-b",
        now=started + timedelta(hours=6),
    )
    assert recovered_too_early is None
    assert store.next_claimable_job_id(now=started + timedelta(hours=6)) is None

    recovered_after_timeout_and_buffer = store.claim(
        job_id="research-task",
        runner_id="runner-b",
        now=started + timedelta(hours=8, minutes=15),
    )
    assert recovered_after_timeout_and_buffer is not None
    assert recovered_after_timeout_and_buffer["attempt_count"] == 2


def test_research_job_store_rejects_finish_from_lost_lease_owner(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_research_task())
    started = datetime(2026, 7, 16, 3, 0, tzinfo=timezone.utc)

    first_claim = store.claim(job_id="research-task", runner_id="runner-a", now=started)
    assert first_claim is not None
    second_claim = store.claim(
        job_id="research-task",
        runner_id="runner-b",
        now=started + timedelta(hours=7),
    )
    assert second_claim is not None

    task = _research_task()
    task.status = TaskStatus.COMPLETED
    stale = store.finish(job_id="research-task", task=task, runner_id="runner-a")
    assert stale == {
        "job_id": "research-task",
        "status": "stale_claim",
        "reason": "research_job_lease_owner_mismatch",
    }
    persisted = store._read("research-task")
    assert persisted is not None
    assert persisted["status"] == "leased"
    assert persisted["lease_owner"] == "runner-b"
    completed = store.finish(job_id="research-task", task=task, runner_id="runner-b")
    assert completed["status"] == "succeeded"


def test_research_job_store_closes_oos_claim_only_after_worker_exit(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "runtime_data" / "research_runner" / "jobs")
    task = _research_task()
    task.metadata.update(
        {
            "research_only_oos": True,
            "research_run_id": "research-task",
            "task_timeout_seconds": 30,
        }
    )
    checkpoint = (
        tmp_path
        / "runtime_data"
        / "stock_selector_prequential_oos"
        / "research-task__prequential_oos__lookahead_11d"
        / "run_state__snapshot_demo.json"
    )
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text(json.dumps({"status": "running"}), encoding="utf-8")
    store.submit(task)
    store.claim(job_id="research-task", runner_id="runner-a")

    result = store.fail_claim_after_worker_exit(
        job_id="research-task",
        runner_id="runner-a",
        error_message="research_worker_hard_timeout:30s",
        timeout_seconds=30,
    )

    assert result["status"] == "failed"
    assert "lease_owner" not in result
    failed_task = result["task"]
    assert isinstance(failed_task, dict)
    metadata = failed_task["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["research_retryable_failure"] is False
    assert metadata["research_worker_timeout"] == {
        "timed_out": True,
        "timeout_seconds": 30,
        "policy": "process_group_terminated_and_claim_closed",
    }
    terminal = json.loads(checkpoint.read_text(encoding="utf-8"))
    assert terminal["status"] == "blocked"
    assert terminal["terminal_reason"] == "research_worker_hard_timeout:30s"

    stale = store.fail_claim_after_worker_exit(
        job_id="research-task",
        runner_id="runner-b",
        error_message="should_not_overwrite",
        timeout_seconds=30,
    )
    assert stale["status"] == "stale_claim"
    assert store._read("research-task") == result


def test_claimed_metadata_patch_survives_worker_timeout_close(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _research_task()
    task.metadata.update({"research_only_oos": True, "task_timeout_seconds": 30})
    store.submit(task)
    claimed = store.claim(job_id="research-task", runner_id="runner-a")
    assert claimed is not None
    running = research_iofast_runner.task_from_research_job(claimed)
    running.metadata_persistor = lambda updates: store.update_claimed_task_metadata(
        job_id="research-task",
        runner_id="runner-a",
        updates=updates,
    )

    assert running.persist_metadata(
        {
            "research_oos_binding": {
                "status": "bound",
                "evidence_id": "research-task__prequential_oos",
                "evidence_path": "runtime_data/stock_selector_prequential_oos/research-task__prequential_oos/prequential_oos_evidence.json",
            }
        }
    )
    result = store.fail_claim_after_worker_exit(
        job_id="research-task",
        runner_id="runner-a",
        error_message="research_worker_hard_timeout:30s",
        timeout_seconds=30,
    )

    failed_task = result["task"]
    assert isinstance(failed_task, dict)
    metadata = failed_task["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["research_oos_binding"]["status"] == "bound"


def test_research_job_store_reports_checkpoint_terminalization_write_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ResearchJobStore(root=tmp_path / "runtime_data" / "research_runner" / "jobs")
    task = _research_task()
    task.metadata.update({"research_only_oos": True, "research_run_id": "research-task"})
    checkpoint = (
        tmp_path
        / "runtime_data"
        / "stock_selector_prequential_oos"
        / "research-task__prequential_oos__lookahead_11d"
        / "run_state__snapshot_demo.json"
    )
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text(json.dumps({"status": "running"}), encoding="utf-8")
    store.submit(task)
    store.claim(job_id="research-task", runner_id="runner-a")

    original_replace = research_iofast_runner.os.replace

    def fail_checkpoint_replace(source: str | bytes, target: str | bytes) -> None:
        if "run_state__snapshot_demo.json" in str(target):
            raise OSError("checkpoint_replace_failed")
        original_replace(source, target)

    monkeypatch.setattr(research_iofast_runner.os, "replace", fail_checkpoint_replace)
    failed_task = _research_task()
    failed_task.status = TaskStatus.FAILED
    failed_task.error_message = "research_worker_hard_timeout:30s"
    result = store.finish(
        job_id="research-task",
        task=failed_task,
        runner_id="runner-a",
    )

    task_payload = result["task"]
    assert isinstance(task_payload, dict)
    assert "research_oos_checkpoint_terminalization_failed:1" in str(task_payload["error_message"])
    terminalization = task_payload["metadata"]["research_oos_checkpoint_terminalization"]
    assert terminalization["status"] == "partial"
    assert terminalization["inspected_count"] == 1
    assert len(terminalization["write_failed_paths"]) == 1
    assert json.loads(checkpoint.read_text(encoding="utf-8"))["status"] == "running"


def test_terminate_worker_process_group_kills_remaining_descendants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProcess:
        pid = 123

        def __init__(self) -> None:
            self.waited = False

        def poll(self) -> int:
            return 0

        def wait(self) -> int:
            self.waited = True
            return 0

    process = FakeProcess()
    signals: list[int] = []
    group_checks = 0
    clock_values = iter((0.0, 0.0, 0.2))

    def fake_killpg(_pid: int, signum: int) -> None:
        nonlocal group_checks
        signals.append(signum)
        if signum == 0:
            group_checks += 1

    monkeypatch.setattr(io_fast_cli.os, "killpg", fake_killpg)
    monkeypatch.setattr(io_fast_cli.time, "monotonic", lambda: next(clock_values))
    monkeypatch.setattr(io_fast_cli.time, "sleep", lambda _seconds: None)

    _terminate_worker_process_group(process, grace_seconds=0.1)  # type: ignore[arg-type]

    assert signals == [io_fast_cli.signal.SIGTERM, 0, 0, io_fast_cli.signal.SIGKILL]
    assert group_checks == 2
    assert process.waited is True


def test_oos_worker_timeout_kills_process_group_before_closing_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProcess:
        pid = 123

        def __init__(self) -> None:
            self.wait_count = 0
            self.exited = False

        def wait(self, timeout: float | None = None) -> int:
            self.wait_count += 1
            if self.wait_count == 1:
                raise subprocess.TimeoutExpired("worker", timeout)
            self.exited = True
            return -15

        def poll(self) -> int:
            return -15 if self.exited else None

    class FakeStore:
        def __init__(self) -> None:
            self.closed_after_exit = False

        def fail_claim_after_worker_exit(self, **_kwargs: object) -> dict[str, str]:
            self.closed_after_exit = process.exited
            return {"status": "failed"}

    process = FakeProcess()
    store = FakeStore()
    monkeypatch.setattr(
        io_fast_cli,
        "_wait_for_worker",
        lambda _process, _timeout: (_ for _ in ()).throw(
            subprocess.TimeoutExpired("worker", 1)
        ),
    )
    monkeypatch.setattr(io_fast_cli, "_terminate_worker_process_group", lambda p: setattr(p, "exited", True))

    result = _run_worker_with_deadline(
        job_id="oos-job",
        runner_id="runner-a",
        timeout_seconds=1,
        store=store,  # type: ignore[arg-type]
        popen_factory=lambda *_args, **_kwargs: process,  # type: ignore[arg-type]
    )

    assert result == 124
    assert store.closed_after_exit is True


def test_killed_oos_worker_closes_lease_without_timeout_continuation(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    store = ResearchJobStore(root=runtime / "research_runner" / "jobs")
    task = _research_task()
    task.metadata.update({
        "research_only_oos": True,
        "research_run_id": task.task_id,
        "allow_timeout_continuation": True,
    })
    checkpoint = (
        runtime / "stock_selector_prequential_oos" / f"{task.task_id}__prequential_oos__lookahead_11d"
        / "run_state__snapshot_demo.json"
    )
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text(json.dumps({"status": "running"}), encoding="utf-8")
    store.submit(task)
    assert store.claim(job_id=task.task_id, runner_id="runner-a") is not None

    def start_killed_worker(_command: list[str], *, start_new_session: bool) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            [sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"],
            start_new_session=start_new_session,
        )

    result = _run_worker_with_deadline(
        job_id=task.task_id,
        runner_id="runner-a",
        timeout_seconds=5,
        store=store,
        popen_factory=start_killed_worker,
    )

    assert result == 128 + signal.SIGKILL
    persisted = store.get_job(job_id=task.task_id)
    assert persisted is not None
    assert persisted["status"] == "failed"
    assert "lease_owner" not in persisted
    finished = persisted["task"]
    assert isinstance(finished, dict)
    reason = f"research_worker_interrupted:signal_{signal.SIGKILL}"
    assert finished["error_message"] == reason
    metadata = finished["metadata"]
    assert isinstance(metadata, dict)
    assert "research_worker_timeout" not in metadata
    terminal = json.loads(checkpoint.read_text(encoding="utf-8"))
    assert terminal["status"] == "blocked"
    assert terminal["terminal_reason"] == reason
    with pytest.raises(ValueError, match="research_oos_timeout_continuation_requires_timeout"):
        store.rerun(job_id=task.task_id)


def test_oos_worker_timeout_continues_same_research_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class FakeStore:
        def rerun(self, *, job_id: str) -> dict[str, object]:
            calls.append(job_id)
            return {"created": True, "job_id": "oos-job-rerun"}

    results = iter((124, 0))
    monkeypatch.setattr(
        io_fast_cli,
        "_run_worker_with_deadline",
        lambda **_kwargs: next(results),
    )

    result = _run_oos_worker_with_continuations(
        job_id="oos-job",
        runner_id="runner-a",
        timeout_seconds=10,
        store=FakeStore(),  # type: ignore[arg-type]
        allow_continuation=True,
    )

    assert result == 0
    assert calls == ["oos-job"]


def test_oos_worker_timeout_is_final_without_explicit_continuation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class FakeStore:
        def rerun(self, *, job_id: str) -> dict[str, object]:
            calls.append(job_id)
            return {"created": True, "job_id": "unexpected-rerun"}

    monkeypatch.setattr(
        io_fast_cli,
        "_run_worker_with_deadline",
        lambda **_kwargs: 124,
    )

    result = _run_oos_worker_with_continuations(
        job_id="oos-job",
        runner_id="runner-a",
        timeout_seconds=10,
        store=FakeStore(),  # type: ignore[arg-type]
    )

    assert result == 124
    assert calls == []


def test_main_applies_declared_hard_timeout_to_non_oos_research_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    class FakeStore:
        def get_job(self, *, job_id: str) -> dict[str, object]:
            assert job_id == "fair25d-job"
            return {"task": {"metadata": {"task_timeout_seconds": 7200}}}

    store = FakeStore()
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(
        io_fast_cli,
        "_parse_args",
        lambda: SimpleNamespace(
            rerun_job_id=None,
            runner_id="runner-test",
            worker=False,
            next=False,
            job_id="fair25d-job",
        ),
    )
    monkeypatch.setattr(io_fast_cli, "ResearchJobStore", lambda: store)
    monkeypatch.setattr(io_fast_cli, "_bootstrap_calendar_facades", lambda: None)
    monkeypatch.setattr(
        io_fast_cli,
        "_run_worker_with_deadline",
        lambda **kwargs: calls.append(kwargs) or 124,
    )

    assert io_fast_cli.main() == 124
    assert calls == [
        {
            "job_id": "fair25d-job",
            "runner_id": "runner-test",
            "timeout_seconds": 7200,
            "store": store,
        }
    ]


def test_research_job_store_allows_only_one_concurrent_claim(tmp_path: Path) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_research_task())
    context = mp.get_context("spawn")
    ready_barrier = context.Barrier(2)
    result_queue = context.Queue()
    processes = [
        context.Process(
            target=_claim_in_process,
            args=(str(tmp_path / "jobs"), runner_id, ready_barrier, result_queue),
        )
        for runner_id in ("runner-a", "runner-b")
    ]
    started = []
    deadline = time.monotonic() + 60
    try:
        for process in processes:
            process.start()
            started.append(process)
        for process in started:
            process.join(timeout=max(0, deadline - time.monotonic()))
            assert process.exitcode == 0, f"{process.name} did not finish cleanly: {process.exitcode}"
        results = [result_queue.get(timeout=2) for _ in started]
    finally:
        for process in started:
            if process.is_alive():
                process.kill()
                process.join(timeout=5)
        result_queue.close()

    assert sum(bool(result["claimed"]) for result in results) == 1
    persisted = store._read("research-task")
    assert persisted is not None
    assert persisted["status"] == "leased"
    assert persisted["attempt_count"] == 1
    assert persisted["lease_owner"] in {"runner-a", "runner-b"}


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
    def __init__(self, result: dict[str, object], monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__([])

        def _refresh(*, task: DataUpdateTask, trace_id: str) -> dict[str, object]:
            task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(result)
            return dict(result)

        monkeypatch.setattr(offline_eval_module, "_execute_trading_plan_fair25d_baseline_refresh", _refresh)

        def _handle(task: DataUpdateTask, _context: object) -> None:
            offline_eval_module._execute_trading_plan_offline_eval(self, task, "test-research-runner")  # type: ignore[arg-type]

        self._handlers[DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL] = _handle


@pytest.mark.parametrize(
    "setup_error", [RuntimeError("setup failed"), ValueError("invalid setup")]
)
@pytest.mark.parametrize("retryable_before_setup", [False, True])
def test_explicit_runner_closes_claim_after_scheduler_setup_failure(
    tmp_path: Path, setup_error: Exception, retryable_before_setup: bool
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _research_task()
    task.metadata["research_retryable_failure"] = retryable_before_setup
    store.submit(task)
    other = _research_task("other")
    other.metadata["months"] = 19
    store.submit(other)
    other_path = tmp_path / "jobs" / "other.json"
    other_before = other_path.read_bytes()
    setup_calls = 0

    def fail_setup() -> object:
        nonlocal setup_calls
        setup_calls += 1
        raise setup_error

    result = run_research_job_once(
        job_id=task.task_id, runner_id="setup-failure-test",
        store=store, scheduler_factory=fail_setup,
    )

    assert result == {"status": "failed", "job_id": task.task_id}
    persisted = json.loads((tmp_path / "jobs" / f"{task.task_id}.json").read_text())
    assert persisted["status"] == "failed"
    assert persisted["attempt_count"] == 1
    assert "lease_owner" not in persisted
    assert "lease_expires_at_utc" not in persisted
    assert persisted["task"]["status"] == "failed"
    assert persisted["task"]["error_message"] == (
        f"research_scheduler_initialization_failed:{type(setup_error).__name__}"
    )
    assert persisted["task"]["metadata"]["research_retryable_failure"] is False
    assert persisted["task"]["metadata"]["months"] == 18
    assert other_path.read_bytes() == other_before
    assert run_research_job_once(
        job_id=task.task_id, runner_id="second-attempt",
        store=store, scheduler_factory=fail_setup,
    ) == {"status": "skipped", "reason": "job_not_claimable", "job_id": task.task_id}
    assert setup_calls == 1


@pytest.mark.parametrize(
    "interruption", [KeyboardInterrupt(), SystemExit(2)]
)
def test_setup_failure_handling_does_not_swallow_running_task_interruptions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interruption: BaseException
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_research_task())
    scheduler = _RunnerScheduler([])
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)

    def interrupt_handler(_task: DataUpdateTask, _context: object) -> None:
        raise interruption

    scheduler._handlers[DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL] = interrupt_handler
    with pytest.raises(type(interruption)):
        run_research_job_once(
            job_id="research-task", runner_id="interruption-test",
            store=store, scheduler_factory=lambda: scheduler,
        )
    persisted = json.loads((tmp_path / "jobs" / "research-task.json").read_text())
    assert persisted["status"] != "succeeded"
    assert "research_scheduler_initialization_failed" not in str(persisted)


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


def test_explicit_runner_finishes_claim_only_after_scheduler_executor_shutdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_research_task())
    events: list[str] = []
    original_finish = store.finish

    def finish_after_shutdown(**kwargs: object) -> dict[str, object]:
        events.append("finish")
        return original_finish(**kwargs)  # type: ignore[arg-type]

    store.finish = finish_after_shutdown  # type: ignore[method-assign]
    scheduler = _RunnerScheduler([])
    scheduler.executor = SimpleNamespace(shutdown=lambda **_kwargs: events.append("shutdown"))
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)

    result = run_research_job_once(
        job_id="research-task",
        runner_id="runner-test",
        store=store,
        scheduler_factory=lambda: scheduler,
    )

    assert result == {"status": "succeeded", "job_id": "research-task"}
    assert events == ["shutdown", "finish"]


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


@pytest.mark.parametrize(
    "business_result,expected_reason",
    [
        ({"generated": False, "status": "error", "reason": "rebuild_all_plan_generation_errors"}, "rebuild_all_plan_generation_errors"),
        ({}, "missing_result"),
        ({"generated": False, "skipped": True, "reason": "current_selector_registry_activation_unavailable"}, "current_selector_registry_activation_unavailable"),
    ],
)
def test_explicit_runner_marks_failed_fair25d_business_result_as_failed_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    business_result: dict[str, object],
    expected_reason: str,
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    store.submit(_fair25d_research_task())
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    monkeypatch.setattr(scheduler_runner, "write_alert_fact", lambda **_kwargs: None)
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    state = SchedulerTaskStateService(host=_StateHost(history_dir))  # type: ignore[arg-type]
    scheduler = _Fair25dRunnerScheduler(business_result, monkeypatch)
    monkeypatch.setattr(scheduler, "persist_task_history", state.persist_task_history)
    callbacks: list[str] = []
    scheduler.task_callbacks["on_task_complete"].append(lambda *_args: callbacks.append("completed"))
    scheduler.task_callbacks["on_task_fail"].append(lambda *_args: callbacks.append("failed"))
    downstream: list[str] = []
    monkeypatch.setattr(scheduler_runner, "_process_dependent_tasks", lambda *_args: downstream.append("advanced"))

    result = run_research_job_once(
        job_id="fair25d-research-task",
        runner_id="runner-test",
        store=store,
        scheduler_factory=lambda: scheduler,
    )

    assert result == {"status": "failed", "job_id": "fair25d-research-task"}
    persisted = store._read("fair25d-research-task")
    assert persisted is not None
    persisted_task = persisted.get("task")
    assert isinstance(persisted_task, dict)
    expected_error = f"fair25d_business_result_failed:{expected_reason}"
    assert persisted_task["error_message"] == expected_error
    history = json.loads((history_dir / "fair25d-research-task.json").read_text(encoding="utf-8"))
    assert history["status"] == "failed"
    assert history["error_message"] == expected_error
    assert callbacks == ["failed"]
    assert downstream == []


def test_fair25d_preserves_first_claim_until_its_snapshot_is_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data import trad_data_snapshot_runtime as snapshots

    claim_time = datetime(2026, 11, 26, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(research_iofast_runner, "_utc_now", lambda: claim_time)
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(snapshots, "HOST_UNIFIED_ROOT", tmp_path)
    cutoffs: list[object] = []

    def plan(*, task: DataUpdateTask) -> dict[str, object]:
        cutoffs.append(task.metadata.get("as_of_date"))
        return {"should_generate": True, "window_end": "2026-11-20"}

    monkeypatch.setattr(
        offline_eval_module, "_build_fair25d_baseline_refresh_plan", plan,
    )
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _fair25d_research_task()
    task.created_at = datetime(2026, 11, 26, 3, 5)
    store.submit(task)
    job_path = tmp_path / "jobs" / f"{task.task_id}.json"
    original = job_path.read_bytes()
    for file_name in (
        "raw/stock/stock_daily/daily/20261120_stock_daily.csv",
        "raw/index/daily/20261120_index_daily.csv",
        "trading_calendar.csv",
    ):
        path = tmp_path / file_name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("cal_date,is_open\n20261120,1\n", encoding="utf-8")

    waiting = run_research_job_once(
        job_id=task.task_id, runner_id="runner-test", store=store,
        scheduler_factory=lambda: pytest.fail("waiting must precede the claim"),
    )
    assert waiting["status"] == "waiting"
    assert waiting["required_end_date"] == "2026-11-20"
    assert job_path.read_bytes() == original

    (tmp_path / snapshots.SNAPSHOT_GENERATION_MARKER_NAME).write_text(json.dumps({
        "schema_version": "trad_data_snapshot_generation_v1", "status": "ready",
        "generation_id": "test-before-claim", "required_end_ymd": "20261120",
    }), encoding="utf-8")
    monkeypatch.setattr(scheduler_runner, "run_data_update_task_preflight", lambda **_kwargs: None)
    scheduler = _Fair25dRunnerScheduler({"generated": True, "status": "ok"}, monkeypatch)
    result = run_research_job_once(
        job_id=task.task_id, runner_id="runner-test", store=store, scheduler_factory=lambda: scheduler,
    )
    assert result["status"] == "succeeded"
    persisted = json.loads(job_path.read_bytes())
    assert persisted["attempt_count"] == 1
    assert cutoffs == ["2026-11-25", "2026-11-25"]
    assert persisted["task"]["metadata"]["as_of_date"] == "2026-11-25"


@pytest.mark.parametrize("explicit_cutoff", [None, "2026-11-20"])
def test_fair25d_recovered_lease_keeps_cutoff_after_midnight(
    tmp_path: Path, explicit_cutoff: str | None,
) -> None:
    store = ResearchJobStore(root=tmp_path / "jobs")
    task = _fair25d_research_task()
    task.created_at = datetime(2026, 11, 25, 3, 5)
    if explicit_cutoff is not None:
        task.metadata["as_of_date"] = explicit_cutoff
    store.submit(task)

    before_midnight = datetime(2026, 11, 25, 15, 50, tzinfo=timezone.utc)
    first = store.claim(job_id=task.task_id, runner_id="first", now=before_midnight)
    assert first is not None
    after_expiry = before_midnight + timedelta(hours=7)
    reopened = store.claim(job_id=task.task_id, runner_id="second", now=after_expiry)
    assert reopened is not None
    assert reopened["attempt_count"] == 2
    for claimed in (first, reopened):
        leased_task = research_iofast_runner.task_from_research_job(claimed)
        assert leased_task.metadata["as_of_date"] == (explicit_cutoff or "2026-11-24")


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
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    state = SchedulerTaskStateService(host=_StateHost(history_dir))  # type: ignore[arg-type]
    scheduler = _Fair25dRunnerScheduler(business_result, monkeypatch)
    monkeypatch.setattr(scheduler, "persist_task_history", state.persist_task_history)

    result = run_research_job_once(
        job_id="fair25d-research-task",
        runner_id="runner-test",
        store=store,
        scheduler_factory=lambda: scheduler,
    )

    assert result == {"status": "succeeded", "job_id": "fair25d-research-task"}
    history = json.loads((history_dir / "fair25d-research-task.json").read_text(encoding="utf-8"))
    assert history["status"] == "completed"
    assert history["error_message"] is None

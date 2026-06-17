from pathlib import Path

import pytest

from zservices.training.training_activity_runtime import (
    list_active_training_tasks,
    prune_stale_active_training_tasks,
    upsert_active_training_task,
)


def test_prune_stale_active_training_tasks_removes_finished_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    batch_path = batch_dir / "batch_done.json"
    batch_path.write_text(
        '{"status":"finished","finished_at_utc":"2026-03-23T10:00:00Z"}\n',
        encoding="utf-8",
    )

    upsert_active_training_task(
        job_key="rl_formal_training",
        task_id="batch_done",
        payload={
            "status": "running",
            "targets": ["stable"],
            "started_at_utc": "2026-03-23T09:00:00Z",
            "result_path": str(batch_path.as_posix()),
        },
    )

    summary = prune_stale_active_training_tasks()

    assert summary["removed_count"] == 1
    assert list_active_training_tasks() == []


def test_list_active_training_tasks_prunes_orphan_running_batch_without_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    batch_path = batch_dir / "batch_orphan.json"
    batch_path.write_text('{"status":"running","results_by_trader_type":{}}\n', encoding="utf-8")

    upsert_active_training_task(
        job_key="rl_formal_training",
        task_id="batch_orphan",
        payload={
            "status": "running",
            "targets": ["trend"],
            "started_at_utc": "2026-03-23T00:00:00Z",
            "result_path": str(batch_path.as_posix()),
        },
    )

    rows = list_active_training_tasks()

    assert rows == []
    path = Path("runtime_data/tmp/active_training_tasks.json")
    assert path.exists()
    assert '"tasks": {}' in path.read_text(encoding="utf-8")


def test_list_active_training_tasks_prunes_orphan_running_high_budget_batch_without_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_path = tmp_path / "runtime_data" / "tmp" / "rl_high_budget_training_progress_last.json"
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    progress_path.write_text('{"status":"running","finished_at_utc":""}\n', encoding="utf-8")

    upsert_active_training_task(
        job_key="rl_high_budget_training",
        task_id="hb_orphan",
        payload={
            "status": "running",
            "targets": ["stable", "trend"],
            "started_at_utc": "2026-03-23T00:00:00Z",
            "result_path": str(progress_path.as_posix()),
        },
    )

    rows = list_active_training_tasks()

    assert rows == []
    path = Path("runtime_data/tmp/active_training_tasks.json")
    assert path.exists()
    assert '"tasks": {}' in path.read_text(encoding="utf-8")


def test_upsert_active_training_task_does_not_raise_when_runtime_state_write_is_locked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    def _raise_locked(*args, **kwargs):
        raise PermissionError("locked")

    monkeypatch.setattr("zservices.training.training_activity_runtime.AtomicFileWriter.write_text", _raise_locked)
    monkeypatch.setattr(Path, "write_text", _raise_locked)

    upsert_active_training_task(
        job_key="rl_high_budget_training",
        task_id="hb_locked",
        payload={
            "status": "running",
            "targets": ["stable"],
            "started_at_utc": "2026-03-23T00:00:00Z",
            "result_path": "runtime_data/tmp/rl_high_budget_training_progress_last.json",
        },
    )

    assert not Path("runtime_data/tmp/active_training_tasks.json").exists()

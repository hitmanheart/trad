import ast
from pathlib import Path

import pytest

from zservices.training.training_activity_runtime import (
    list_active_training_tasks,
    prune_stale_active_training_tasks,
    upsert_active_training_task,
)


def test_training_activity_runtime_import_surface_stays_allowlisted() -> None:
    root = Path(__file__).resolve().parents[3]
    runtime_module = "zservices.training.training_activity_runtime"
    allowed_paths = {
        Path("tools/diagnostics/check_rl_optuna_batch_readiness.py"),
        Path("tools/diagnostics/show_rl_optuna_batch_progress.py"),
        Path("tools/rl_manual_compat_runtime_helpers.py"),
        Path("tools/run_rl_manual_compat_training.py"),
        Path("tools/run_rl_training_from_schedule.py"),
        Path("tools/show_rl_training_progress.py"),
        Path("zui/services/rl_training_data_service.py"),
        Path("zui/services/system_overview_operations.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if runtime_module not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == runtime_module:
                            violations.append(f"{relative_path.as_posix()}: import {runtime_module}")
                elif isinstance(node, ast.ImportFrom) and node.module == runtime_module:
                    violations.append(f"{relative_path.as_posix()}: from {runtime_module} import ...")

    assert not violations, (
        "training_activity_runtime 只允许训练 CLI/progress helper 与 UI/readout 消费；"
        "不得把 active_training_tasks facts-only 状态接入正式调度裁决、模型发布或交易链路。\n"
        + "\n".join(violations)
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


def test_list_active_training_tasks_prunes_orphan_running_manual_compat_batch_without_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_path = tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_progress_last.json"
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    progress_path.write_text('{"status":"running","finished_at_utc":""}\n', encoding="utf-8")

    upsert_active_training_task(
        job_key="rl_manual_compat_training",
        task_id="manual_compat_orphan",
        payload={
            "status": "running",
            "targets": ["explorer"],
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


def test_list_active_training_tasks_prunes_running_batch_when_child_manifest_completed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_explorer_demo"
    batch_dir.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        '{"status":"completed","finished_at_utc":"2026-03-23T10:00:00Z"}\n',
        encoding="utf-8",
    )

    batch_path = batch_dir / "batch_running_child_done.json"
    batch_path.write_text(
        (
            '{'
            '"status":"running",'
            '"results_by_trader_type":{'
            '"explorer":{'
            '"status":"running",'
            '"result":{"manifest_path":"'
            + str(manifest_path.as_posix())
            + '"}'
            "}"
            "}"
            "}\n"
        ),
        encoding="utf-8",
    )

    upsert_active_training_task(
        job_key="rl_formal_training",
        task_id="batch_running_child_done",
        payload={
            "status": "running",
            "targets": ["explorer"],
            "started_at_utc": "2026-03-23T09:00:00Z",
            "result_path": str(batch_path.as_posix()),
        },
    )

    rows = list_active_training_tasks()

    assert rows == []
    path = Path("runtime_data/tmp/active_training_tasks.json")
    assert path.exists()
    assert '"tasks": {}' in path.read_text(encoding="utf-8")


def test_list_active_training_tasks_prunes_older_overlapping_running_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: False,
    )
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    older_batch_path = batch_dir / "batch_older.json"
    newer_batch_path = batch_dir / "batch_newer.json"
    older_batch_path.write_text('{"status":"running","results_by_trader_type":{}}\n', encoding="utf-8")
    newer_batch_path.write_text('{"status":"running","results_by_trader_type":{}}\n', encoding="utf-8")

    upsert_active_training_task(
        job_key="rl_formal_training",
        task_id="batch_older",
        payload={
            "status": "running",
            "targets": ["trend"],
            "started_at_utc": "2026-03-23T09:00:00Z",
            "updated_at_utc": "2026-03-23T09:00:00Z",
            "result_path": str(older_batch_path.as_posix()),
        },
    )
    upsert_active_training_task(
        job_key="rl_formal_training",
        task_id="batch_newer",
        payload={
            "status": "running",
            "targets": ["trend"],
            "started_at_utc": "2026-03-23T09:05:00Z",
            "updated_at_utc": "2026-03-23T09:05:00Z",
            "result_path": str(newer_batch_path.as_posix()),
        },
    )

    rows = list_active_training_tasks()

    assert len(rows) == 1
    assert rows[0]["task_id"] == "batch_newer"
    path = Path("runtime_data/tmp/active_training_tasks.json")
    payload = path.read_text(encoding="utf-8")
    assert "batch_newer" in payload
    assert "batch_older" not in payload

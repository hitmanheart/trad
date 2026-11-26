import ast
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from zservices.training.training_activity_runtime import (
    list_active_training_tasks,
    prune_stale_active_training_tasks,
    reconcile_orphan_training_run_manifests,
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
        Path("zservices/jobs/data_update_scheduler/__main__.py"),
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
        "training_activity_runtime 只允许训练 CLI/progress helper、启动恢复与 UI/readout 消费；"
        "不得把 active_training_tasks facts-only 状态接入正式调度裁决、模型发布或交易链路。\n"
        + "\n".join(violations)
    )


def test_reconcile_orphan_training_run_manifest_closes_failed_runtime_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_orphan"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text(
        '{"run_id":"rl_stable_orphan","created_at_utc":"2026-03-23T00:00:00Z",'
        '"status":"running","trader_type":"stable","metadata":{}}\n',
        encoding="utf-8",
    )
    artifact_manifest = run_dir / "model_artifacts" / "manifest.json"
    artifact_manifest.parent.mkdir()
    artifact_payload = (
        '{"run_id":"artifact_identity","created_at_utc":"2026-03-23T00:00:00Z",'
        '"status":"running","trader_type":"stable"}\n'
    )
    artifact_manifest.write_text(artifact_payload, encoding="utf-8")
    progress_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    (progress_dir / "rl_stable_orphan.json").write_text('{"status":"running"}\n', encoding="utf-8")
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: True,
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime.best_effort_write_run_receipt",
        lambda **kwargs: "runtime_data/tmp/run_receipts/orphan.json",
    )

    result = reconcile_orphan_training_run_manifests(
        now=datetime(2026, 3, 23, 1, 0, tzinfo=timezone.utc),
    )

    assert result["recovered_count"] == 1
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    assert manifest["error"] == "training_interrupted:orphaned_runtime_manifest"
    assert artifact_manifest.read_text(encoding="utf-8") == artifact_payload
    progress = json.loads((progress_dir / "rl_stable_orphan.json").read_text(encoding="utf-8"))
    assert progress["status"] == "failed"


def test_reconcile_orphan_training_progress_without_manifest_closes_failed_runtime_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    run_id = "rl_trend_orphan_progress"
    progress_path = progress_dir / f"{run_id}.json"
    progress_path.write_text(
        json.dumps({
            "run_id": run_id,
            "trader_type": "trend",
            "status": "running",
            "stage": "init",
            "started_at_utc": "2026-03-23T00:00:00Z",
            "manifest_path": str(tmp_path / "runtime_data" / "training_runs" / run_id / "manifest.json"),
        }) + "\n",
        encoding="utf-8",
    )
    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: targets == ["trend"],
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime.best_effort_write_run_receipt",
        lambda **kwargs: receipts.append(kwargs) or "runtime_data/tmp/run_receipts/orphan.json",
    )

    result = reconcile_orphan_training_run_manifests(
        now=datetime(2026, 3, 23, 1, 0, tzinfo=timezone.utc),
    )

    assert result["recovered_count"] == 1
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert progress["status"] == "failed"
    assert progress["stage"] == "interrupted"
    assert progress["error"] == "training_interrupted:orphaned_runtime_progress_without_manifest"
    assert receipts[0]["payload"]["manifest_present"] is False


@pytest.mark.parametrize("blocker", ["active_task", "training_lock", "manifest_run_id"])
def test_reconcile_orphan_training_progress_preserves_ambiguous_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    blocker: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    progress_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    run_id = "rl_trend_orphan_progress"
    progress_path = progress_dir / f"{run_id}.json"
    progress_path.write_text(
        json.dumps({
            "run_id": run_id,
            "trader_type": "trend",
            "status": "running",
            "started_at_utc": "2026-03-23T00:00:00Z",
        }) + "\n",
        encoding="utf-8",
    )
    active_path = tmp_path / "runtime_data" / "tmp" / "active_training_tasks.json"
    if blocker == "active_task":
        active_path.parent.mkdir(parents=True, exist_ok=True)
        active_started_at = datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")
        active_path.write_text(
            json.dumps({"tasks": {"rl_formal_training:" + run_id: {
                "job_key": "rl_formal_training",
                "task_id": run_id,
                "status": "running",
                "targets": ["trend"],
                "started_at_utc": active_started_at,
            }}}) + "\n",
            encoding="utf-8",
        )
    elif blocker == "manifest_run_id":
        manifest_dir = tmp_path / "runtime_data" / "training_runs" / "legacy_directory"
        manifest_dir.mkdir(parents=True)
        (manifest_dir / "manifest.json").write_text(
            json.dumps({"run_id": run_id, "status": "completed"}),
            encoding="utf-8",
        )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: blocker != "training_lock",
    )

    result = reconcile_orphan_training_run_manifests(
        active_tasks_path=active_path,
        now=datetime(2026, 3, 23, 1, 0, tzinfo=timezone.utc),
    )

    assert result["recovered_count"] == 0
    assert json.loads(progress_path.read_text(encoding="utf-8"))["status"] == "running"


def test_reconcile_orphan_training_run_manifest_preserves_current_registry_reference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_current"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        '{"run_id":"rl_stable_current","created_at_utc":"2026-03-23T00:00:00Z",'
        '"status":"running","trader_type":"stable"}\n',
        encoding="utf-8",
    )
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        '{"incumbents":{"stable":{"manifest_path":"/app/'
        + str(manifest_path.relative_to(tmp_path)).replace("\\", "/")
        + '"}}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: True,
    )

    result = reconcile_orphan_training_run_manifests(
        registry_path=registry_path,
        now=datetime(2026, 3, 23, 1, 0, tzinfo=timezone.utc),
    )

    assert result["recovered_count"] == 0
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["status"] == "running"


def test_reconcile_orphan_training_run_manifests_scans_explicit_legacy_roots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / "runtime_data" / "research" / "optuna" / "study" / "trial" / "training_runs" / "rl_trend_orphan"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        '{"run_id":"rl_trend_orphan","created_at_utc":"2026-03-23T00:00:00Z",'
        '"status":"running","trader_type":"trend"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: True,
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime.best_effort_write_run_receipt",
        lambda **kwargs: "runtime_data/tmp/run_receipts/orphan.json",
    )

    result = reconcile_orphan_training_run_manifests(
        training_runs_roots=(tmp_path / "runtime_data" / "research" / "optuna",),
        now=datetime(2026, 3, 23, 1, 0, tzinfo=timezone.utc),
    )

    assert result["recovered_count"] == 1
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["status"] == "failed"


def test_reconcile_optuna_trial_leaves_study_manifest_to_study_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    optuna_root = Path("runtime_data/research/optuna")
    study = optuna_root / "s_a1b2c3d4e5f60123"
    trial = study / "t000" / "training_runs" / "rl_trend_interrupted"
    trial.mkdir(parents=True)
    study_manifest = study / "manifest.json"
    study_bytes = b'{"study_id":"trend-study","trader_type":"trend","status":"running"}\n'
    study_manifest.write_bytes(study_bytes)
    manifest = trial / "manifest.json"
    manifest.write_text(
        '{"run_id":"rl_trend_interrupted","created_at_utc":"2026-03-23T00:00:00Z",'
        '"trader_type":"trend","status":"running"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime._are_all_rl_batch_locks_free",
        lambda targets: True,
    )
    monkeypatch.setattr(
        "zservices.training.training_activity_runtime.best_effort_write_run_receipt",
        lambda **kwargs: kwargs["receipt_id"],
    )

    first = reconcile_orphan_training_run_manifests(
        training_runs_roots=(optuna_root,), stale_running_grace_seconds=0,
    )
    second = reconcile_orphan_training_run_manifests(
        training_runs_roots=(optuna_root.absolute(),), stale_running_grace_seconds=0,
    )

    assert study_manifest.read_bytes() == study_bytes
    assert first["recovered_count"] == 1
    assert second["recovered_count"] == 0
    trial_payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert trial_payload["error"] == "training_interrupted:orphaned_runtime_manifest"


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
        job_key="rl_manual_compat_training",
        task_id="manual_compat_locked",
        payload={
            "status": "running",
            "targets": ["stable"],
            "started_at_utc": "2026-03-23T00:00:00Z",
            "result_path": "runtime_data/tmp/rl_manual_compat_training_progress_last.json",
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

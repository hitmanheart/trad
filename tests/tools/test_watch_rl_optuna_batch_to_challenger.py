"""
文件路径：tests/tools/test_watch_rl_optuna_batch_to_challenger.py
文件名：test_watch_rl_optuna_batch_to_challenger.py
文件职责：
- 验证 Optuna batch -> challenger watcher 的 readiness 判定；
- 验证它能识别同一 batch 已存在的 challenger report，避免重复开跑；
- 验证它能正确归一化 /app runtime 路径并匹配 challenger report。
"""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path

import tools.watch_rl_optuna_batch_to_challenger as m
from tests.fixtures.common import JsonFileWriter


def test_build_launch_readiness_waits_for_batch_completion() -> None:
    out = m._build_launch_readiness(
        {"status": "running"},
        [],
        None,
        scan_status="ok",
    )

    assert out["status"] == "waiting_batch_completion"
    assert out["blockers"] == ["optuna_batch_not_completed:running"]


def test_build_launch_readiness_reports_existing_running_challenger() -> None:
    out = m._build_launch_readiness(
        {"status": "completed"},
        [],
        {"status": "running"},
        scan_status="ok",
    )

    assert out["status"] == "challenger_already_running"


def test_build_launch_readiness_reports_ready_when_completed_and_idle() -> None:
    out = m._build_launch_readiness(
        {"status": "completed"},
        [],
        None,
        scan_status="ok",
    )

    assert out["status"] == "ready"
    assert out["blockers"] == []


def test_scan_scheduler_iofast_conflicts_returns_scan_failed_when_docker_binary_missing(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir(parents=True, exist_ok=True)

    def _raise_oserror(*args, **kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "run", _raise_oserror)

    out = m._scan_scheduler_iofast_conflicts(repo_root=repo_root, service="scheduler_iofast")

    assert out["status"] == "scan_failed"
    assert out["returncode"] == -1
    assert out["conflicting_processes"] == []
    assert "docker_compose_exec_unavailable" in str(out["stderr"])


def test_read_matching_challenger_report_matches_batch_summary_path_from_app_runtime(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    batch_summary_path = repo_root / "runtime_data" / "experiments" / "optuna_batch" / "demo" / "summary.json"
    json_file_writer(batch_summary_path, {"status": "completed", "batch_id": "demo"})
    report_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger" / "report_a.json"
    json_file_writer(
        report_path,
        {
            "status": "running",
            "generated_at_utc": "2026-06-05T11:30:00Z",
            "generated_schedule_path": "runtime_data/tmp/rl_periodic_scratch_challenger/report_a/schedule.json",
            "profile": {
                "optuna_batch_summary_path": "/app/runtime_data/experiments/optuna_batch/demo/summary.json",
            },
        },
    )

    out = m._read_matching_challenger_report(
        repo_root=repo_root,
        batch_summary_path=batch_summary_path,
        not_before_utc=datetime(2026, 6, 5, 11, 0, 0, tzinfo=timezone.utc),
    )

    assert out is not None
    assert out["path"] == report_path.resolve()
    assert out["status"] == "running"


def test_read_matching_challenger_report_filters_older_reports(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    batch_summary_path = repo_root / "runtime_data" / "experiments" / "optuna_batch" / "demo" / "summary.json"
    json_file_writer(batch_summary_path, {"status": "completed", "batch_id": "demo"})
    report_dir = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    json_file_writer(
        report_dir / "old.json",
        {
            "status": "finished",
            "generated_at_utc": "2026-06-05T10:00:00Z",
            "profile": {
                "optuna_batch_summary_path": "/app/runtime_data/experiments/optuna_batch/demo/summary.json",
            },
        },
    )
    fresh = report_dir / "fresh.json"
    json_file_writer(
        fresh,
        {
            "status": "finished",
            "generated_at_utc": "2026-06-05T12:00:00Z",
            "profile": {
                "optuna_batch_summary_path": "/app/runtime_data/experiments/optuna_batch/demo/summary.json",
            },
        },
    )

    out = m._read_matching_challenger_report(
        repo_root=repo_root,
        batch_summary_path=batch_summary_path,
        not_before_utc=datetime(2026, 6, 5, 11, 0, 0, tzinfo=timezone.utc),
    )

    assert out is not None
    assert out["path"] == fresh.resolve()


def test_extract_best_params_snapshot_from_completed_batch_summary() -> None:
    out = m._extract_best_params_snapshot(
        {
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "study_id": "optuna_stable_demo",
                    "best_value": 0.12,
                    "best_params": {"learning_rate": 0.0003, "gamma": 0.99},
                    "objective_mode": "formal_delta_anchor_v1",
                    "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                    "holding_alignment_status": "aligned",
                    "holding_alignment_band": "band_20d",
                    "best_trial_selection_reason": "secondary_acceptance_preferred",
                    "completed_trial_count": 6,
                    "failed_trial_count": 0,
                    "summary_path": "runtime_data/experiments/optuna/optuna_stable_demo/summary.json",
                    "manifest_path": "runtime_data/experiments/optuna/optuna_stable_demo/manifest.json",
                }
            ]
        }
    )

    assert out == [
        {
            "trader_type": "stable",
            "study_id": "optuna_stable_demo",
            "best_value": 0.12,
            "param_target": "",
            "best_params": {"learning_rate": 0.0003, "gamma": 0.99},
            "best_algo_overrides": {},
            "best_schedule_overrides": {},
            "objective_mode": "formal_delta_anchor_v1",
            "secondary_acceptance_mode": "holding_drawdown_guard_v1",
            "holding_alignment_status": "aligned",
            "holding_alignment_band": "band_20d",
            "best_trial_selection_reason": "secondary_acceptance_preferred",
            "completed_trial_count": 6,
            "failed_trial_count": 0,
            "summary_path": "runtime_data/experiments/optuna/optuna_stable_demo/summary.json",
            "manifest_path": "runtime_data/experiments/optuna/optuna_stable_demo/manifest.json",
        }
    ]


def test_try_acquire_launch_claim_is_exclusive_and_reusable(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    batch_summary_path = repo_root / "runtime_data" / "experiments" / "optuna_batch" / "demo" / "summary.json"
    json_file_writer(batch_summary_path, {"status": "completed", "batch_id": "demo"})

    first = m._try_acquire_launch_claim(repo_root=repo_root, batch_summary_path=batch_summary_path, stale_after_sec=900)
    second = m._try_acquire_launch_claim(repo_root=repo_root, batch_summary_path=batch_summary_path, stale_after_sec=900)

    assert first["status"] == "acquired"
    assert second["status"] == "busy"
    assert Path(str(first["path"])).resolve() == Path(str(second["path"])).resolve()

    m._release_launch_claim(Path(str(first["path"])))
    third = m._try_acquire_launch_claim(repo_root=repo_root, batch_summary_path=batch_summary_path, stale_after_sec=900)

    assert third["status"] == "acquired"


def test_watch_returns_already_running_when_launch_claim_is_busy(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    batch_summary_path = repo_root / "runtime_data" / "experiments" / "optuna_batch" / "demo" / "summary.json"
    json_file_writer(batch_summary_path, {"status": "completed", "batch_id": "demo"})

    claim = m._try_acquire_launch_claim(repo_root=repo_root, batch_summary_path=batch_summary_path, stale_after_sec=900)
    assert claim["status"] == "acquired"
    monkeypatch.setattr(
        m,
        "_scan_scheduler_iofast_conflicts",
        lambda repo_root, service: {"status": "ok", "conflicting_processes": [], "returncode": 0, "stderr": ""},
    )

    out = m.watch_rl_optuna_batch_to_challenger(
        repo_root=repo_root,
        batch_summary_path=batch_summary_path,
        service="scheduler_iofast",
        poll_sec=1,
        max_wait_sec=5,
        report_wait_sec=5,
        launch_log_path=repo_root / "runtime_data" / "tmp" / "launch.log",
        log_path=repo_root / "runtime_data" / "tmp" / "watch.log",
        wait_challenger_finish=False,
        finish_summary_out_path=repo_root / "runtime_data" / "tmp" / "finish_summary.txt",
        finish_log_path=repo_root / "runtime_data" / "tmp" / "finish.log",
    )

    assert out["status"] == "challenger_already_running"
    assert str(out["launch_claim_path"]).endswith(".json")

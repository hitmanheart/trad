"""
文件路径：tests/tools/test_check_rl_optuna_batch_readiness.py
文件名：test_check_rl_optuna_batch_readiness.py
文件职责：
- 验证 RL Optuna 较重 research-only 批次 readiness 工具会汇总最近 batch 对齐状态与 scheduler_iofast 占用结论；
- 确保该工具只写 runtime_data/tmp 只读产物，不改正式 latest/history/manifest。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.diagnostics import check_rl_optuna_batch_readiness as m


def test_build_rl_optuna_batch_readiness_marks_not_ready_for_alignment_and_busy_scheduler(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        m,
        "build_optional_capabilities_view_model",
        lambda **kwargs: {
            "optuna_batch_latest": {
                "status": "completed",
                "batch_id": "optuna_batch_demo",
                "study_tag": "demo",
                "headline": "最近一次 RL Optuna 批量研究：optuna_batch_demo",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "completed_trader_count": 4,
                "failed_trader_count": 0,
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_demo/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_demo/manifest.json",
                "diagnostics": {
                    "objective_mode": "formal_delta_anchor_v1",
                    "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                    "schedule_mode": "smoke",
                    "n_trials_requested": 1,
                    "stage1_timesteps": 24,
                    "stage2_timesteps": 12,
                    "eval_episodes": 1,
                    "requested_max_parallel_traders": 4,
                    "effective_max_parallel_traders": 4,
                    "incumbent_alignment_rows": [
                        {
                            "trader_type": "stable",
                            "status": "registry_signature_mismatch",
                            "incumbent_candidate_source": "registry_signature_mismatch_fallback_best_eligible",
                            "mismatch_keys": ["feature_set_id", "observation_feature_count"],
                            "root_cause_hints": [
                                "training_manifest_enables_distribution_risk_candidate_features_but_current_registry_incumbent_does_not"
                            ],
                        },
                        {
                            "trader_type": "trend",
                            "status": "aligned_to_registry",
                            "incumbent_candidate_source": "registry",
                            "mismatch_keys": [],
                        },
                        {
                            "trader_type": "opportunistic",
                            "status": "aligned_to_registry",
                            "incumbent_candidate_source": "registry",
                            "mismatch_keys": [],
                        },
                        {
                            "trader_type": "explorer",
                            "status": "aligned_to_registry",
                            "incumbent_candidate_source": "registry",
                            "mismatch_keys": [],
                        },
                    ],
                },
            },
            "optuna_batch_last_completed": {},
        },
    )
    monkeypatch.setattr(
        m,
        "_scan_scheduler_iofast_conflicts",
        lambda repo_root: {
            "status": "busy",
            "returncode": 0,
            "conflicting_processes": ["python -m tools.run_fair25d_local_intent_shadow_attribution"],
            "stderr": "",
        },
    )

    out = m.build_rl_optuna_batch_readiness(repo_root=repo_root, runtime_root=runtime_root)

    assert out["status"] == "not_ready"
    assert "training_container_busy_with_conflicting_tasks" in out["blockers"]
    assert any("rl_optuna_alignment_not_ready:stable" in item for item in out["blockers"])
    assert any(
        "root_cause_hints=training_manifest_enables_distribution_risk_candidate_features_but_current_registry_incumbent_does_not"
        in item
        for item in out["blockers"]
    )
    assert out["scheduler_iofast_scan"]["status"] == "busy"
    assert out["latest_optuna_batch"]["batch_id"] == "optuna_batch_demo"
    assert out["readiness_batch_source"] == "latest_batch_fallback"


def test_write_rl_optuna_batch_readiness_artifact_and_ready_state(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        m,
        "build_optional_capabilities_view_model",
        lambda **kwargs: {
            "optuna_batch_latest": {
                "status": "completed",
                "batch_id": "optuna_batch_ready",
                "study_tag": "ready",
                "headline": "最近一次 RL Optuna 批量研究：optuna_batch_ready",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "completed_trader_count": 4,
                "failed_trader_count": 0,
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_ready/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_ready/manifest.json",
                "diagnostics": {
                    "objective_mode": "formal_delta_anchor_v1",
                    "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                    "schedule_mode": "smoke",
                    "n_trials_requested": 1,
                    "stage1_timesteps": 24,
                    "stage2_timesteps": 12,
                    "eval_episodes": 1,
                    "requested_max_parallel_traders": 4,
                    "effective_max_parallel_traders": 4,
                    "incumbent_alignment_rows": [
                        {
                            "trader_type": trader,
                            "status": "aligned_to_registry",
                            "incumbent_candidate_source": "registry",
                            "mismatch_keys": [],
                        }
                        for trader in ("stable", "trend", "opportunistic", "explorer")
                    ],
                },
            },
            "optuna_batch_last_completed": {},
        },
    )
    monkeypatch.setattr(
        m,
        "_scan_scheduler_iofast_conflicts",
        lambda repo_root: {
            "status": "ok",
            "returncode": 0,
            "conflicting_processes": [],
            "stderr": "",
        },
    )

    out = m.build_rl_optuna_batch_readiness(repo_root=repo_root, runtime_root=runtime_root)
    path = m.write_rl_optuna_batch_readiness_artifact(out, runtime_root=runtime_root)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert out["status"] == "ready"
    assert out["blockers"] == []
    assert path == runtime_root / "tmp" / "rl_optuna_batch_readiness.json"
    assert payload["status"] == "ready"


def test_build_rl_optuna_batch_readiness_allows_research_isolated_signature_aligned_rows(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        m,
        "build_optional_capabilities_view_model",
        lambda **kwargs: {
            "optuna_batch_latest": {
                "status": "completed",
                "batch_id": "optuna_batch_research_isolated",
                "study_tag": "research_isolated",
                "headline": "最近一次 RL Optuna 批量研究：optuna_batch_research_isolated",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "completed_trader_count": 4,
                "failed_trader_count": 0,
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_research_isolated/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_research_isolated/manifest.json",
                "diagnostics": {
                    "objective_mode": "formal_money_primary_v1",
                    "secondary_acceptance_mode": "formal_quality_guard_v2_wide_v1",
                    "schedule_mode": "formal",
                    "n_trials_requested": 6,
                    "stage1_timesteps": 200000,
                    "stage2_timesteps": 80000,
                    "eval_episodes": 12,
                    "requested_max_parallel_traders": 4,
                    "effective_max_parallel_traders": 4,
                    "incumbent_alignment_rows": [
                        {
                            "trader_type": trader,
                            "status": "research_isolated_signature_aligned",
                            "incumbent_candidate_source": "disabled_by_metadata",
                            "mismatch_keys": [],
                        }
                        for trader in ("stable", "trend", "opportunistic", "explorer")
                    ],
                },
            },
            "optuna_batch_last_completed": {},
        },
    )
    monkeypatch.setattr(
        m,
        "_scan_scheduler_iofast_conflicts",
        lambda repo_root: {
            "status": "ok",
            "returncode": 0,
            "conflicting_processes": [],
            "stderr": "",
        },
    )

    out = m.build_rl_optuna_batch_readiness(repo_root=repo_root, runtime_root=runtime_root)

    assert out["status"] == "ready"
    assert out["blockers"] == []
    assert "incumbent 签名兼容对齐" in out["guidance"]


def test_build_rl_optuna_batch_readiness_prefers_last_completed_batch_over_latest_failed_pointer(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        m,
        "build_optional_capabilities_view_model",
        lambda **kwargs: {
            "optuna_batch_latest": {
                "status": "failed",
                "batch_id": "optuna_batch_failed_latest",
                "study_tag": "failed_latest",
                "headline": "最近一次 RL Optuna 批量研究：optuna_batch_failed_latest",
                "trader_types": ["stable", "trend"],
                "completed_trader_count": 0,
                "failed_trader_count": 2,
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_failed_latest/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_failed_latest/manifest.json",
            },
            "optuna_batch_last_completed": {
                "status": "completed",
                "pointer_kind": "last_completed_batch",
                "batch_id": "optuna_batch_ready_completed",
                "study_tag": "ready_completed",
                "headline": "最近一次成功完成的 RL Optuna 批量研究：optuna_batch_ready_completed",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "completed_trader_count": 4,
                "failed_trader_count": 0,
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_ready_completed/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_ready_completed/manifest.json",
                "diagnostics": {
                    "objective_mode": "formal_money_primary_v1",
                    "secondary_acceptance_mode": "formal_quality_guard_v2_wide_v1",
                    "schedule_mode": "formal",
                    "n_trials_requested": 6,
                    "stage1_timesteps": 200000,
                    "stage2_timesteps": 80000,
                    "eval_episodes": 12,
                    "requested_max_parallel_traders": 4,
                    "effective_max_parallel_traders": 4,
                    "incumbent_alignment_rows": [
                        {
                            "trader_type": trader,
                            "status": "aligned_to_registry",
                            "incumbent_candidate_source": "registry",
                            "mismatch_keys": [],
                        }
                        for trader in ("stable", "trend", "opportunistic", "explorer")
                    ],
                },
            },
        },
    )
    monkeypatch.setattr(
        m,
        "_scan_scheduler_iofast_conflicts",
        lambda repo_root: {
            "status": "ok",
            "returncode": 0,
            "conflicting_processes": [],
            "stderr": "",
        },
    )

    out = m.build_rl_optuna_batch_readiness(repo_root=repo_root, runtime_root=runtime_root)

    assert out["status"] == "ready"
    assert out["readiness_batch_source"] == "last_completed_batch"
    assert out["latest_optuna_batch"]["status"] == "failed"
    assert out["last_completed_optuna_batch"]["batch_id"] == "optuna_batch_ready_completed"
    assert out["batch_used_for_readiness"]["batch_id"] == "optuna_batch_ready_completed"


def test_build_rl_optuna_batch_readiness_blocks_missing_declared_child_artifact(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_missing_child"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    (batch_root / "summary.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "batch_id": batch_id,
                "study_tag": "missing_child",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "trader_runs": [
                    {
                        "trader_type": "stable",
                        "study_id": "optuna_stable_missing_child",
                        "summary_path": "/app/runtime_data/experiments/optuna/optuna_stable_missing_child/summary.json",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    rows = [
        {
            "trader_type": trader,
            "status": "aligned_to_registry",
            "incumbent_candidate_source": "registry",
            "mismatch_keys": [],
        }
        for trader in ("stable", "trend", "opportunistic", "explorer")
    ]
    monkeypatch.setattr(
        m,
        "build_optional_capabilities_view_model",
        lambda **kwargs: {
            "optuna_batch_latest": {
                "status": "completed",
                "batch_id": batch_id,
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "completed_trader_count": 4,
                "failed_trader_count": 0,
                "summary_path": str(batch_root / "summary.json"),
                "manifest_path": str(batch_root / "manifest.json"),
                "diagnostics": {"incumbent_alignment_rows": rows},
            },
            "optuna_batch_last_completed": {},
        },
    )
    monkeypatch.setattr(
        m,
        "_scan_scheduler_iofast_conflicts",
        lambda repo_root: {"status": "ok", "returncode": 0, "conflicting_processes": [], "stderr": ""},
    )

    out = m.build_rl_optuna_batch_readiness(repo_root=repo_root, runtime_root=runtime_root)

    assert out["status"] == "not_ready"
    assert "rl_optuna_batch_child_artifact_missing:optuna_stable_missing_child" in out["blockers"]
    assert out["batch_used_for_readiness"]["diagnostics"]["progress_status"] == "artifact_missing"
    assert out["batch_used_for_readiness"]["diagnostics"]["progress_missing_artifact_count"] == 1


def test_scan_scheduler_iofast_conflicts_falls_back_to_runtime_when_docker_unavailable(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "tmp").mkdir(parents=True, exist_ok=True)
    (runtime_root / "production_aligned_replay_runtime.json").write_text(
        json.dumps({"status": "running", "channel": "demo_compare"}, ensure_ascii=False),
        encoding="utf-8",
    )

    def _raise_docker_missing(*args, **kwargs):
        del args, kwargs
        raise FileNotFoundError("docker")

    monkeypatch.setattr(m.subprocess, "run", _raise_docker_missing)
    monkeypatch.setattr(
        m,
        "build_rl_optuna_batch_progress",
        lambda **kwargs: {
            "status": "running",
            "batch": {"batch_id": "optuna_batch_running_demo"},
        },
    )
    monkeypatch.setattr(
        m,
        "list_active_training_tasks",
        lambda **kwargs: [
            {"job_key": "rl_manual_compat_training", "task_id": "demo_task", "status": "running"}
        ],
    )

    out = m._scan_scheduler_iofast_conflicts(repo_root)

    assert out["status"] == "busy"
    assert out["scan_mode"] == "runtime_fallback"
    assert any("runtime_progress:rl_optuna_batch:optuna_batch_running_demo:status=running" == item for item in out["conflicting_processes"])
    assert any("runtime_active_training:rl_manual_compat_training:demo_task" == item for item in out["conflicting_processes"])
    assert any("runtime_replay:production_aligned_replay:demo_compare:status=running" == item for item in out["conflicting_processes"])


def test_scan_scheduler_iofast_conflicts_runtime_fallback_reads_local_proc(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    (repo_root / "runtime_data" / "tmp").mkdir(parents=True, exist_ok=True)

    def _raise_docker_missing(*args, **kwargs):
        del args, kwargs
        raise FileNotFoundError("docker")

    monkeypatch.setattr(m.subprocess, "run", _raise_docker_missing)
    monkeypatch.setattr(m, "build_rl_optuna_batch_progress", lambda **kwargs: {"status": "completed"})
    monkeypatch.setattr(m, "list_active_training_tasks", lambda **kwargs: [])
    monkeypatch.setattr(
        m,
        "_scan_local_proc_conflicts",
        lambda: ["local_proc:python tools/run_optuna_research_once.py --trader-type trend"],
    )

    out = m._scan_scheduler_iofast_conflicts(repo_root)

    assert out["status"] == "busy"
    assert out["scan_mode"] == "runtime_fallback"
    assert any("local_proc:python tools/run_optuna_research_once.py" in item for item in out["conflicting_processes"])


def test_scan_training_container_conflicts_includes_app_container(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    calls: list[str] = []

    class _Proc:
        def __init__(self, *, stdout: str, returncode: int = 0, stderr: str = "") -> None:
            self.stdout = stdout
            self.returncode = returncode
            self.stderr = stderr

    def _fake_run(args, **kwargs):
        del kwargs
        container = str(args[4])
        calls.append(container)
        if container == "app":
            return _Proc(stdout="python tools/run_optuna_research_once.py --trader-type trend\n")
        return _Proc(stdout="sleep infinity\n")

    monkeypatch.setattr(m.subprocess, "run", _fake_run)

    out = m._scan_scheduler_iofast_conflicts(repo_root)

    assert calls == ["scheduler_iofast", "app"]
    assert out["status"] == "busy"
    assert any("app:python tools/run_optuna_research_once.py" in item for item in out["conflicting_processes"])
    assert len(out["containers"]) == 2


def test_conflict_process_scan_ignores_shell_wrapper_text_and_matches_python_argv() -> None:
    assert not m._is_conflicting_python_command(
        "sh -lc 'python tools/run_optuna_research_once.py --trader-type trend'"
    )
    assert not m._is_conflicting_python_command(
        "python tools/diagnostics/check_rl_optuna_batch_readiness.py --json"
    )
    assert m._is_conflicting_python_command(
        "python tools/run_optuna_research_once.py --trader-type trend"
    )
    assert m._is_conflicting_python_command(
        "python -m tools.run_rl_training_from_schedule --mode formal"
    )

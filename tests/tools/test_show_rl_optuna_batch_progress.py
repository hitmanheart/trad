"""
文件路径：tests/tools/test_show_rl_optuna_batch_progress.py
文件名：test_show_rl_optuna_batch_progress.py
文件职责：
- 验证 RL Optuna batch 进度工具会汇总运行中 study 的 sqlite / progress / manifest 信息；
- 确保该工具只写 runtime_data/tmp 只读产物，不改正式 latest/history/manifest。
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from tests.fixtures.common import JsonFileWriter
from tools.diagnostics import show_rl_optuna_batch_progress as m


def _seed_study_db(
    db_path: Path,
    *,
    completed: list[tuple[int, float]],
    running: list[int],
    completed_params: dict[int, dict[str, float]] | None = None,
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "create table trials (trial_id integer primary key, number integer, state text, datetime_start text, datetime_complete text)"
        )
        cur.execute(
            "create table trial_values (trial_id integer, objective integer, value real, value_type text)"
        )
        cur.execute(
            "create table trial_params (trial_id integer, param_name text, param_value real)"
        )
        trial_id = 1
        params_by_trial = dict(completed_params or {})
        for number, value in completed:
            cur.execute(
                "insert into trials(trial_id, number, state, datetime_start, datetime_complete) values (?, ?, 'COMPLETE', '2026-06-04 13:00:00', '2026-06-04 14:00:00')",
                (trial_id, number),
            )
            cur.execute(
                "insert into trial_values(trial_id, objective, value, value_type) values (?, 0, ?, 'FINITE')",
                (trial_id, value),
            )
            for name, param_value in dict(params_by_trial.get(number) or {}).items():
                cur.execute(
                    "insert into trial_params(trial_id, param_name, param_value) values (?, ?, ?)",
                    (trial_id, str(name), float(param_value)),
                )
            trial_id += 1
        for number in running:
            cur.execute(
                "insert into trials(trial_id, number, state, datetime_start, datetime_complete) values (?, ?, 'RUNNING', '2026-06-04 15:00:00', null)",
                (trial_id, number),
            )
            trial_id += 1
        conn.commit()
    finally:
        conn.close()


def test_build_rl_optuna_batch_progress_reads_live_studies(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl4trader_formal_hb_nt6_20260604_053617"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(
        batch_root / "summary.json",
        {
            "status": "running",
            "study_tag": "rl4trader_formal_hb_nt6",
            "trader_types": ["stable", "trend"],
            "schedule_mode": "formal",
            "window_days": 80,
            "window_size": 20,
        },
    )

    stable_root = runtime_root / "experiments" / "optuna" / "optuna_stable_rl4trader_formal_hb_nt6_20260604_053622"
    trend_root = runtime_root / "experiments" / "optuna" / "optuna_trend_rl4trader_formal_hb_nt6_20260604_053622"

    _seed_study_db(
        stable_root / "study.sqlite3",
        completed=[(0, 0.12)],
        running=[1],
        completed_params={
            0: {
                "batch_size": 1.0,
                "n_steps": 1.0,
                "learning_rate": 1e-4,
            }
        },
    )
    _seed_study_db(trend_root / "study.sqlite3", completed=[], running=[0])

    stable_progress = stable_root / "trial_runtime" / "trial_001" / "tmp" / "rl_training_progress" / "stable.json"
    json_file_writer(
        stable_progress,
        {
            "trader_type": "stable",
            "status": "running",
            "stage": "stage1",
            "updated_at_utc": "2026-06-04T08:50:50Z",
            "overall": {"percent": 12.5},
            "stage_progress": {"percent": 17.5, "eta_sec": 4800},
        },
    )
    stable_manifest = stable_root / "trial_runtime" / "trial_001" / "training_runs" / "rl_stable_demo" / "manifest.json"
    json_file_writer(
        stable_manifest,
        {
            "status": "running",
            "metrics": {
                "compare": {
                    "challenger_score": 0.42,
                    "promotion_decision": {
                        "challenger_profitability_metric_used": "profitability_after_fee",
                        "challenger_compare_summary": {
                            "recent_profitability_after_fee": -0.03,
                            "profitability_after_fee": 0.08,
                        },
                    },
                },
                "eval": {
                    "profitability_mean": 0.31,
                    "max_drawdown_mean": -0.12,
                    "win_rate_mean": 0.55,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.02},
                },
            },
        },
    )
    stable_best_manifest = stable_root / "trial_runtime" / "trial_000" / "training_runs" / "rl_stable_best" / "manifest.json"
    json_file_writer(
        stable_best_manifest,
        {
            "status": "completed",
            "metrics": {
                "compare": {
                    "challenger_score": 0.36,
                    "promotion_decision": {
                        "challenger_profitability_metric_used": "profitability_after_fee",
                        "challenger_compare_summary": {
                            "recent_profitability_after_fee": -0.01,
                            "profitability_after_fee": 0.12,
                        },
                    },
                },
                "eval": {
                    "profitability_mean": 0.28,
                    "max_drawdown_mean": -0.10,
                    "win_rate_mean": 0.57,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.01},
                },
            },
        },
    )

    trend_progress = trend_root / "trial_runtime" / "trial_000" / "tmp" / "rl_training_progress" / "trend.json"
    json_file_writer(
        trend_progress,
        {
            "trader_type": "trend",
            "status": "running",
            "stage": "eval",
            "updated_at_utc": "2026-06-04T08:38:23Z",
        },
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["status"] == "running"
    assert out["batch"]["batch_id"] == batch_id
    assert out["batch"]["study_tag"] == "rl4trader_formal_hb_nt6"
    assert out["artifact_contract"]["snapshot_only"] is True
    assert out["artifact_contract"]["requires_manual_refresh"] is True
    assert "--write-json" in str(out["artifact_contract"]["refresh_command"])
    assert out["curriculum_alignment"]["status"] == "aligned"
    assert out["curriculum_alignment"]["by_trader"]["stable"]["base_window_days"] == 80
    assert out["diagnostics"]["study_count"] == 2
    assert out["diagnostics"]["n_trials_requested"] is None
    assert out["diagnostics"]["total_materialized_trials"] == 3
    assert out["diagnostics"]["total_completed_trials"] == 1
    assert out["diagnostics"]["max_progress_file_age_sec"] >= 0
    assert out["leaderboard"][0]["trader_type"] == "stable"
    assert out["leaderboard"][0]["best_completed_value"] == 0.12
    stable = next(item for item in out["studies"] if item["trader_type"] == "stable")
    trend = next(item for item in out["studies"] if item["trader_type"] == "trend")
    assert stable["trial_count_semantics"] == "sqlite_materialized_trials"
    assert stable["materialized_trials"] == 2
    assert stable["requested_trials"] is None
    assert stable["completed_trials"] == 1
    assert stable["running_trials"] == 1
    assert stable["trial_number"] == 1
    assert stable["last_completed_value"] == 0.12
    assert stable["best_completed_trial_number"] == 0
    assert stable["best_completed_value"] == 0.12
    assert stable["best_completed_params"]["batch_size"] == 64
    assert stable["best_completed_params"]["n_steps"] == 128
    assert stable["overall_percent"] == 12.5
    assert stable["eta_sec"] == 4800
    assert stable["challenger_score"] == 0.42
    assert stable["profitability_after_fee_root"] == -0.02
    assert stable["recent_profitability_after_fee"] == -0.03
    assert stable["best_completed_profitability_after_fee_root"] == -0.01
    assert stable["best_completed_recent_profitability_after_fee"] == -0.01
    assert stable["best_completed_quality_gate_passed"] is None
    assert stable["best_completed_model_gate_reason"] is None
    assert stable["progress_file_age_sec"] >= 0
    assert stable["manifest_file_age_sec"] >= 0
    assert stable["progress_file_mtime_utc"]
    assert stable["manifest_file_mtime_utc"]
    assert trend["trial_number"] == 0
    assert trend["stage"] == "eval"


def test_build_rl_optuna_batch_progress_exposes_preferred_best_and_quality_flags(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl2trader_phase1_execfocus_20260622_075702"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(
        batch_root / "summary.json",
        {
            "status": "running",
            "study_tag": "rl2trader_phase1_execfocus",
            "trader_types": ["opportunistic"],
            "schedule_mode": "formal",
            "window_days": 80,
            "window_size": 20,
        },
    )

    study_root = runtime_root / "experiments" / "optuna" / "optuna_opportunistic_rl2trader_phase1_execfocus_20260622_075709"
    _seed_study_db(study_root / "study.sqlite3", completed=[(0, -49.0), (1, -41.0)], running=[])
    json_file_writer(
        study_root / "summary.json",
        {
            "n_trials_requested": 6,
            "best_trial_selection_reason": "secondary_proxy_preferred_no_full_pass",
            "best_trial": {
                "trial_number": 0,
                "objective_value": -49.0,
                "quality_gate_passed": False,
                "evidence_gate_passed": True,
            },
        },
    )
    best_manifest = study_root / "trial_runtime" / "trial_001" / "training_runs" / "rl_opportunistic_best" / "manifest.json"
    json_file_writer(
        best_manifest,
        {
            "status": "completed",
            "metrics": {
                "compare": {
                    "challenger_score": -0.61,
                    "promotion_decision": {
                        "reason": "challenger_quality_gate_failed",
                        "challenger_profitability_metric_used": "profitability_after_fee",
                        "challenger_compare_summary": {
                            "quality_gate_passed": False,
                            "evidence_gate_passed": True,
                            "recent_profitability_after_fee": 0.008,
                            "profitability_after_fee": -0.079,
                        },
                    },
                },
                "eval": {
                    "profitability_mean": -0.09,
                    "max_drawdown_mean": -0.15,
                    "win_rate_mean": 0.39,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.16},
                },
            },
        },
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    study = out["studies"][0]
    leader = out["leaderboard"][0]
    assert study["best_completed_trial_number"] == 1
    assert study["best_completed_value"] == -41.0
    assert study["preferred_best_trial_number"] == 0
    assert study["preferred_best_value"] == -49.0
    assert study["preferred_best_selection_reason"] == "secondary_proxy_preferred_no_full_pass"
    assert study["preferred_best_quality_gate_passed"] is False
    assert study["preferred_best_evidence_gate_passed"] is True
    assert study["best_completed_quality_gate_passed"] is False
    assert study["best_completed_evidence_gate_passed"] is True
    assert study["best_completed_model_gate_reason"] == "challenger_quality_gate_failed"
    assert leader["best_completed_quality_gate_passed"] is False
    assert leader["best_completed_model_gate_reason"] == "challenger_quality_gate_failed"
    assert leader["preferred_best_trial_number"] == 0
    assert leader["preferred_best_selection_reason"] == "secondary_proxy_preferred_no_full_pass"


def test_write_rl_optuna_batch_progress_artifact(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    payload = {"status": "running", "studies": []}
    path = m.write_rl_optuna_batch_progress_artifact(payload, runtime_root=runtime_root)

    assert path == runtime_root / "tmp" / "rl_optuna_batch_progress.json"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "running"


def test_batch_progress_surfaces_missing_declared_child_artifact(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_missing_child_20260708"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(
        batch_root / "summary.json",
        {
            "status": "completed",
            "study_tag": "missing_child",
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "study_id": "optuna_stable_missing_child_20260708",
                    "summary_path": "/app/runtime_data/experiments/optuna/optuna_stable_missing_child_20260708/summary.json",
                }
            ],
        },
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["status"] == "artifact_missing"
    assert out["diagnostics"]["study_count"] == 1
    assert out["diagnostics"]["missing_artifact_study_count"] == 1
    assert out["studies"][0]["artifact_status"] == "missing"
    assert out["studies"][0]["trader_type"] == "stable"


def test_read_json_if_exists_treats_directory_as_missing(tmp_path: Path) -> None:
    directory = tmp_path / "not-a-file"
    directory.mkdir()

    assert m._read_json_if_exists(directory) == {}


def test_build_rl_optuna_batch_progress_infers_preferred_best_without_summary_best_trial(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl2trader_phase1_execfocus_80d_realign_20260622_120755"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(
        batch_root / "summary.json",
        {
            "status": "running",
            "study_tag": "rl2trader_phase1_execfocus_80d_realign_20260622",
            "trader_types": ["opportunistic"],
            "schedule_mode": "formal",
            "window_days": 80,
            "window_size": 20,
        },
    )

    study_root = (
        runtime_root
        / "experiments"
        / "optuna"
        / "optuna_opportunistic_rl2trader_phase1_execfocus_80d_realign_20260622_20260622_120759"
    )
    _seed_study_db(study_root / "study.sqlite3", completed=[(0, -60.0), (2, -62.0), (1, -59.0)], running=[])
    json_file_writer(
        study_root / "summary.json",
        {
            "trader_type": "opportunistic",
            "secondary_acceptance_mode": "formal_quality_guard_v2_wide_v1",
            "n_trials_requested": 6,
        },
    )

    trial0_manifest = study_root / "trial_runtime" / "trial_000" / "training_runs" / "rl_opportunistic_t0" / "manifest.json"
    json_file_writer(
        trial0_manifest,
        {
            "status": "completed",
            "metadata": {"optuna_param_target": "schedule_overrides"},
            "metrics": {
                "quality_gate": {"passed": False},
                "evidence_gate": {"passed": True},
                "compare": {
                    "challenger_score": -0.61,
                    "promotion_decision": {
                        "reason": "challenger_quality_gate_failed",
                        "challenger_compare_summary": {
                            "quality_gate_passed": False,
                            "evidence_gate_passed": True,
                            "recent_profitability_after_fee": 0.008,
                            "profitability_after_fee": -0.16,
                            "risk_adjusted_return": 0.2,
                            "max_drawdown_mean": -0.15,
                        },
                    },
                },
                "eval": {
                    "profitability_mean": -0.09,
                    "max_drawdown_mean": -0.15,
                    "win_rate_mean": 0.39,
                    "risk_adjusted_return_mean": 0.2,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.16},
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 10,
                        "buy_zero_fill_count_mean": 1,
                        "buy_partial_fill_count_mean": 0,
                        "buy_lot_size_blocked_count_mean": 0,
                        "buy_fill_ratio_total_mean": 0.82,
                    },
                },
            },
        },
    )
    trial1_manifest = study_root / "trial_runtime" / "trial_001" / "training_runs" / "rl_opportunistic_t1" / "manifest.json"
    json_file_writer(
        trial1_manifest,
        {
            "status": "completed",
            "metadata": {"optuna_param_target": "schedule_overrides"},
            "metrics": {
                "quality_gate": {"passed": False},
                "evidence_gate": {"passed": True},
                "compare": {
                    "challenger_score": -0.50,
                    "promotion_decision": {
                        "reason": "challenger_quality_gate_failed",
                        "challenger_compare_summary": {
                            "quality_gate_passed": False,
                            "evidence_gate_passed": True,
                            "recent_profitability_after_fee": 0.004,
                            "profitability_after_fee": -0.26,
                            "risk_adjusted_return": 0.1,
                            "max_drawdown_mean": -0.16,
                        },
                    },
                },
                "eval": {
                    "profitability_mean": -0.10,
                    "max_drawdown_mean": -0.16,
                    "win_rate_mean": 0.38,
                    "risk_adjusted_return_mean": 0.1,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.26},
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 10,
                        "buy_zero_fill_count_mean": 7,
                        "buy_partial_fill_count_mean": 2,
                        "buy_lot_size_blocked_count_mean": 7,
                        "buy_fill_ratio_total_mean": 0.20,
                    },
                },
            },
        },
    )
    trial2_manifest = study_root / "trial_runtime" / "trial_002" / "training_runs" / "rl_opportunistic_t2" / "manifest.json"
    json_file_writer(
        trial2_manifest,
        {
            "status": "completed",
            "metadata": {"optuna_param_target": "schedule_overrides"},
            "metrics": {
                "quality_gate": {"passed": False},
                "evidence_gate": {"passed": True},
                "compare": {
                    "challenger_score": -0.70,
                    "promotion_decision": {
                        "reason": "challenger_quality_gate_failed",
                        "challenger_compare_summary": {
                            "quality_gate_passed": False,
                            "evidence_gate_passed": True,
                            "recent_profitability_after_fee": -0.02,
                            "profitability_after_fee": -0.22,
                            "risk_adjusted_return": -0.1,
                            "max_drawdown_mean": -0.20,
                        },
                    },
                },
                "eval": {
                    "profitability_mean": -0.13,
                    "max_drawdown_mean": -0.20,
                    "win_rate_mean": 0.35,
                    "risk_adjusted_return_mean": -0.1,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.22},
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 10,
                        "buy_zero_fill_count_mean": 5,
                        "buy_partial_fill_count_mean": 2,
                        "buy_lot_size_blocked_count_mean": 2,
                        "buy_fill_ratio_total_mean": 0.30,
                    },
                },
            },
        },
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    study = out["studies"][0]
    leader = out["leaderboard"][0]
    assert study["best_completed_trial_number"] == 1
    assert study["best_completed_value"] == -59.0
    assert study["preferred_best_trial_number"] == 0
    assert study["preferred_best_value"] == -60.0
    assert study["preferred_best_selection_reason"] == "secondary_proxy_preferred_no_full_pass"
    assert study["preferred_best_quality_gate_passed"] is False
    assert study["preferred_best_evidence_gate_passed"] is True
    assert study["preferred_best_proxy_score"] is not None
    assert study["preferred_best_manifest_path"].endswith("/trial_000/training_runs/rl_opportunistic_t0/manifest.json")
    assert study["preferred_best_differs_from_objective_best"] is True
    assert leader["preferred_best_trial_number"] == 0
    assert leader["preferred_best_selection_reason"] == "secondary_proxy_preferred_no_full_pass"


def test_build_rl_optuna_batch_progress_marks_curriculum_divergence_from_batch_summary(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl2trader_phase1_execfocus_20260622_075702"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(
        batch_root / "summary.json",
        {
            "status": "running",
            "study_tag": "rl2trader_phase1_execfocus",
            "trader_types": ["opportunistic", "explorer"],
            "schedule_mode": "formal",
            "window_days": 365,
            "window_size": 20,
        },
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["curriculum_alignment"]["status"] == "diverged_from_base_schedule"
    assert out["curriculum_alignment"]["by_trader"]["opportunistic"]["requested_window_days"] == 365
    assert out["curriculum_alignment"]["by_trader"]["opportunistic"]["base_window_days"] == 80


def test_build_rl_optuna_batch_progress_marks_stale_running_when_progress_is_corrupted_and_no_active_tasks(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl4trader_formal_nt43_money_primary_pertrader_wide_v3_20260614_021132"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(batch_root / "summary.json", {"status": "running"})

    trend_root = runtime_root / "experiments" / "optuna" / "optuna_trend_rl4trader_formal_nt43_money_primary_pertrader_wide_v3_20260614_021138"
    _seed_study_db(trend_root / "study.sqlite3", completed=[(0, 0.01)], running=[1])

    corrupted_progress = trend_root / "trial_runtime" / "trial_001" / "tmp" / "rl_training_progress" / "trend.json"
    corrupted_progress.parent.mkdir(parents=True, exist_ok=True)
    corrupted_progress.write_bytes(b"\x00" * 512)

    monkeypatch.setattr(m, "_list_active_rl_training_tasks", lambda: [])

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["status"] == "stale_running_without_active_training_task"
    assert out["diagnostics"]["active_study_count"] == 0
    assert out["diagnostics"]["active_training_task_count"] == 0
    assert out["diagnostics"]["stale_running_study_count"] == 1
    trend = out["studies"][0]
    assert trend["running_trials"] == 1
    assert trend["progress_parse_error"] is True
    assert trend["runtime_health"] == "stale_running_progress_corrupted"


def test_resolve_latest_batch_id_keeps_explicit_pointer_over_unpointed_running_batch(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    batch_root = runtime_root / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)

    old_batch = batch_root / "optuna_batch_rl4trader_formal_delta_hb_nt7_20260605_102155"
    old_batch.mkdir(parents=True, exist_ok=True)
    json_file_writer(batch_root / "optuna_batch_last.json", {"batch_id": old_batch.name})
    old_mtime = (batch_root / "optuna_batch_last.json").stat().st_mtime
    os.utime(batch_root / "optuna_batch_last.json", (old_mtime - 60, old_mtime - 60))

    new_batch = batch_root / "optuna_batch_rl4trader_formal_delta_hb_nt8_20260606_224724"
    new_batch.mkdir(parents=True, exist_ok=True)
    (new_batch / "child_logs").mkdir(parents=True, exist_ok=True)
    json_file_writer(new_batch / "summary.json", {"status": "running"})

    resolved = m._resolve_latest_batch_id(runtime_root)

    assert resolved == old_batch.name


def test_resolve_latest_batch_id_returns_unavailable_when_pointer_missing(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    batch_root = runtime_root / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)
    old_batch = batch_root / "optuna_batch_old"
    new_batch = batch_root / "optuna_batch_new"
    old_batch.mkdir()
    new_batch.mkdir()
    old_mtime = new_batch.stat().st_mtime
    os.utime(old_batch, (old_mtime - 60, old_mtime - 60))

    resolved = m._resolve_latest_batch_id(runtime_root)

    assert resolved == ""


def test_build_progress_marks_unpointed_history_as_unavailable(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    (runtime_root / "experiments" / "optuna_batch" / "optuna_batch_old").mkdir(parents=True)

    payload = m.build_rl_optuna_batch_progress(
        repo_root=tmp_path,
        runtime_root=runtime_root,
    )

    assert payload["status"] == "missing"
    assert payload["batch"]["batch_id"] == ""
    assert payload["batch"]["summary_exists"] is False


def test_resolve_latest_batch_id_does_not_fallback_to_completed_batch(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
    monkeypatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    batch_root = runtime_root / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)

    completed_batch = batch_root / "optuna_batch_completed"
    completed_batch.mkdir()
    json_file_writer(completed_batch / "summary.json", {"status": "completed"})

    stale_running_batch = batch_root / "optuna_batch_stale_running"
    stale_running_batch.mkdir()
    json_file_writer(stale_running_batch / "summary.json", {"status": "running"})
    os.utime(stale_running_batch, (completed_batch.stat().st_mtime + 60,) * 2)

    monkeypatch.setattr(m, "_list_active_rl_training_tasks", lambda: [])

    assert m._resolve_latest_batch_id(runtime_root) == ""


def test_resolve_latest_batch_id_accepts_running_batch_with_matching_active_task(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
    monkeypatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    batch_root = runtime_root / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)

    completed_batch = batch_root / "optuna_batch_completed"
    completed_batch.mkdir()
    json_file_writer(completed_batch / "summary.json", {"status": "completed"})

    running_batch = batch_root / "optuna_batch_live_running"
    running_batch.mkdir()
    json_file_writer(running_batch / "summary.json", {"status": "running"})
    os.utime(running_batch, (completed_batch.stat().st_mtime + 60,) * 2)

    monkeypatch.setattr(
        m,
        "_list_active_rl_training_tasks",
        lambda: [{"job_key": "rl_formal_training", "task_id": running_batch.name, "status": "running"}],
    )

    assert m._resolve_latest_batch_id(runtime_root) == running_batch.name


def test_build_rl_optuna_batch_progress_reads_child_roots_from_batch_summary(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_new_layout_demo_20260721_010000"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    child_root = runtime_root / "research" / "optuna" / "s_demo123"
    _seed_study_db(child_root / "study.sqlite3", completed=[(0, 0.12)], running=[])
    json_file_writer(
        batch_root / "summary.json",
        {
            "status": "completed",
            "study_tag": "new_layout_demo",
            "trader_types": ["explorer"],
            "n_trials_requested": 1,
            "trader_runs": [
                {
                    "trader_type": "explorer",
                    "study_id": "optuna_explorer_new_layout_demo",
                    "summary_path": "/app/runtime_data/research/optuna/s_demo123/summary.json",
                }
            ],
        },
    )
    json_file_writer(
        child_root / "summary.json",
        {"status": "completed", "trader_type": "explorer"},
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["status"] == "completed"
    assert out["diagnostics"]["study_count"] == 1
    assert out["studies"][0]["trader_type"] == "explorer"
    assert out["studies"][0]["materialized_trials"] == 1

"""
文件路径：tests/tools/test_run_optuna_research_batch.py
文件名：test_run_optuna_research_batch.py
文件职责：验证 RL Optuna 批量研究 runner 会复用统一并发外壳、聚合 child summary，并把 batch 产物隔离写到 optuna_batch 目录。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import run_optuna_research_batch as m


def test_optuna_config_registers_trend_risk_exit_repair_section() -> None:
    payload = json.loads(Path("config/optuna_research_config.json").read_text(encoding="utf-8"))
    section_targets = payload.get("section_targets")
    assert isinstance(section_targets, dict)
    assert section_targets.get("schedule_overrides_trend_risk_exit_repair_v1") == "schedule_overrides"

    param_space = payload.get("param_space")
    assert isinstance(param_space, dict)
    section = param_space.get("schedule_overrides_trend_risk_exit_repair_v1")
    assert isinstance(section, dict)
    assert section["risk_pressure_reward_scale"]["values"] == [0.3]
    assert section["preferred_holding_count_min"]["low"] == 4
    assert section["preferred_holding_count_max"]["high"] == 6
    assert section["turnover_penalty_coef"]["values"] == [0.00045, 0.0006]
    assert section["fine_selection_priority_ratio"]["values"] == [0.25, 0.3]


def test_optuna_config_registers_trend_churn_repair_section() -> None:
    payload = json.loads(Path("config/optuna_research_config.json").read_text(encoding="utf-8"))
    section_targets = payload.get("section_targets")
    assert isinstance(section_targets, dict)
    assert section_targets.get("schedule_overrides_trend_churn_repair_v1") == "schedule_overrides"

    param_space = payload.get("param_space")
    assert isinstance(param_space, dict)
    section = param_space.get("schedule_overrides_trend_churn_repair_v1")
    assert isinstance(section, dict)
    assert section["turnover_penalty_coef"]["values"] == [0.0006, 0.0008]
    assert section["preferred_holding_count_min"]["low"] == 3
    assert section["preferred_holding_count_max"]["high"] == 5
    assert section["max_position_size"]["values"] == [0.35, 0.45]
    assert section["fine_selection_min_ordered_count"]["values"] == [96, 128]


def _child_summary(
    *,
    trader: str,
    best_value: float,
    aligned: bool,
    quality_gate_passed: bool = True,
    selection_artifact_path: str = "",
    best_trial_selection_artifact_path: str = "",
) -> dict:
    holding_status = "aligned" if aligned else "shorter_than_style_band"
    failure_breakdown = (
        {
            "status": "accepted",
            "primary_reason": "accepted",
            "business_bucket": "accepted",
            "reason_tags": ["accepted"],
        }
        if aligned
        else {
            "status": "blocked",
            "primary_reason": "holding_alignment_shorter_than_style_band",
            "business_bucket": "style_alignment",
            "reason_tags": ["holding_alignment_shorter_than_style_band"],
        }
    )
    return {
        "status": "completed",
        "study_id": f"optuna_{trader}_demo",
        "objective_mode": "formal_money_primary_v1",
        "secondary_acceptance_mode": "formal_quality_guard_v2_wide_v1",
        "best_value": best_value,
        "best_params": {"learning_rate": 0.0003},
        "completed_trial_count": 2,
        "failed_trial_count": 0,
        "best_trial_selection_reason": "secondary_acceptance_preferred" if aligned else "objective_only_no_secondary_acceptance_pass",
        "selection_artifact_path": selection_artifact_path,
        "artifacts": {
            "summary_path": f"runtime_data/research/optuna/s_{trader}_demo/summary.json",
            "manifest_path": f"runtime_data/research/optuna/s_{trader}_demo/manifest.json",
            "trials_path": f"runtime_data/research/optuna/s_{trader}_demo/trials.json",
        },
        "best_trial": {
            "quality_gate_passed": quality_gate_passed,
            "evidence_gate_passed": True,
            "selection_artifact_path": best_trial_selection_artifact_path,
            "holding_alignment": {
                "status": holding_status,
                "primary_style_band": "band_20d",
            },
        },
        "best_trial_failure_breakdown": failure_breakdown,
        "compare_contract": {
            "alignment_mode": "formal-current",
            "fairness_window_days": 25,
            "money_primary_metric": "rolling_20d_profitability_after_fee_p50",
        },
        "artifact_namespace": {
            "scope": "optuna_study",
            "study_id": f"optuna_{trader}_demo",
            "trader_type": trader,
        },
    }


def test_extract_trader_run_recovers_best_trial_materialized_selection_artifact(tmp_path: Path) -> None:
    selection_path = "/app/runtime_data/research/optuna/s_demo/t000/training_runs/rl_explorer_demo/selection_symbols.json"
    out = m._extract_trader_run(
        trader_type="explorer",
        result={
            "returncode": 0,
            "stdout": json.dumps(
                _child_summary(
                    trader="explorer",
                    best_value=0.1,
                    aligned=True,
                    best_trial_selection_artifact_path=selection_path,
                ),
                ensure_ascii=False,
            ),
            "stderr": "",
        },
        logs_root=tmp_path,
    )

    assert out["status"] == "completed"
    assert out["selection_artifact_path"] == selection_path


def test_run_optuna_research_batch_writes_summary_and_aggregates(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")
    snapshot_root = runtime_root / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-06-21_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    (snapshot_root / "2026-06-22_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")

    def _fake_run_trader_batches(**kwargs):
        assert kwargs["trader_arg"] == "--trader-type"
        assert kwargs["residual_process_prefix"] == "python tools/run_optuna_research_once.py"
        assert kwargs["max_parallel_traders"] == 2
        assert kwargs["logs_root"].name == "child_logs"
        base_command = list(kwargs["base_command"])
        assert "--skip-last-pointer" in base_command
        assert "--json" in base_command
        assert "--study-tag" in base_command
        assert "--objective-mode" in base_command
        assert base_command[base_command.index("--objective-mode") + 1] == "formal_money_primary_v1"
        assert "--secondary-acceptance-mode" in base_command
        assert (
            base_command[base_command.index("--secondary-acceptance-mode") + 1]
            == "formal_quality_guard_v2_wide_v1"
        )
        assert base_command[base_command.index("--as-of-date") + 1] == "2026-06-22"
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["status"] == "running"
        assert running_summary["as_of_date"] == "2026-06-22"
        assert running_summary["compare_contract"]["window_end"] == "2026-06-22"
        assert running_summary["n_trials_requested"] == 3
        assert running_summary["curriculum_alignment"]["status"] == "diverged_from_base_schedule"
        assert running_summary["curriculum_alignment"]["by_trader"]["stable"]["requested_window_days"] == 120
        assert running_manifest["status"] == "running"
        assert running_manifest["n_trials_requested"] == 3
        assert running_manifest["curriculum_alignment"]["status"] == "diverged_from_base_schedule"
        return {
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"wave_index": 1, "traders": ["stable", "trend"], "returncodes": {"stable": 0, "trend": 0}}],
            "wall_seconds": 12.5,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="stable", best_value=0.11, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 5.2,
                },
                "trend": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="trend", best_value=0.07, aligned=False), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 5.8,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["stable", "trend"],
        max_parallel_traders=2,
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=3,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=32,
        stage2_timesteps=16,
        eval_episodes=2,
        window_days=120,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=3,
        max_fine_symbols=2,
        base_seed=321,
        symbols=["000001.SZ"],
        study_tag="rl_batch",
    )

    assert summary["status"] == "completed"
    assert summary["as_of_date"] == "2026-06-22"
    assert summary["compare_contract"]["window_end"] == "2026-06-22"
    assert summary["param_section_resolution"]["status"] == "not_applicable"
    assert summary["completed_trader_count"] == 2
    assert summary["failed_trader_count"] == 0
    assert summary["aggregate"]["aligned_best_trial_count"] == 1
    assert summary["aggregate"]["quality_gate_passed_count"] == 2
    assert summary["aggregate"]["best_value_by_trader"]["stable"] == 0.11
    assert summary["aggregate"]["holding_alignment_status_by_trader"]["trend"] == "shorter_than_style_band"
    assert summary["aggregate"]["best_trial_failure_primary_reason_counts"]["accepted"] == 1
    assert summary["aggregate"]["best_trial_failure_bucket_counts"]["style_alignment"] == 1
    assert summary["best_trial_failure_breakdown_summary"]["dominant_primary_reason"] == "accepted"
    assert summary["best_trial_failure_breakdown_summary"]["by_trader"]["trend"]["business_bucket"] == "style_alignment"
    assert summary["curriculum_alignment"]["status"] == "diverged_from_base_schedule"
    assert summary["compare_contract"]["alignment_mode"] == "formal-current"
    assert summary["artifact_namespace"]["scope"] == "optuna_batch"
    assert "rl_batch" in summary["batch_id"]
    assert len(summary["trader_runs"]) == 2

    artifacts = dict(summary["artifacts"] or {})
    summary_path = Path(str(artifacts["summary_path"]))
    manifest_path = Path(str(artifacts["manifest_path"]))
    history_path = Path(str(artifacts["history_path"]))
    last_path = Path(str(artifacts["last_path"]))
    last_completed_path = Path(str(artifacts["last_completed_path"]))
    stdout_path = Path(str(summary["trader_runs"][0]["stdout_path"]))
    assert summary_path.exists() is True
    assert manifest_path.exists() is True
    assert history_path.exists() is True
    assert last_path.exists() is True
    assert last_completed_path.exists() is True
    assert stdout_path.exists() is True
    algo_overrides_path = Path(str(artifacts["algo_overrides_path"]))
    algo_overrides_report_path = Path(str(artifacts["algo_overrides_report_path"]))
    assert algo_overrides_path.exists() is True
    assert algo_overrides_report_path.exists() is True
    assert json.loads(algo_overrides_path.read_text(encoding="utf-8")) == {
        "stable": {"learning_rate": 0.0003},
        "trend": {"learning_rate": 0.0003},
    }

    persisted = json.loads(summary_path.read_text(encoding="utf-8"))
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    last_completed_payload = json.loads(last_completed_path.read_text(encoding="utf-8"))
    assert persisted["aggregate"]["aligned_best_trial_count"] == 1
    assert persisted["param_section_resolution"]["status"] == "not_applicable"
    assert persisted["curriculum_alignment"]["by_trader"]["stable"]["base_window_days"] == 80
    assert persisted["compare_contract"]["fairness_window_days"] == 25
    assert persisted["artifact_namespace"]["scope"] == "optuna_batch"
    assert isinstance(persisted["trace_id"], str)
    assert persisted["request_fingerprint"] == persisted["inputs_fingerprint"]["sha1_12"]
    assert persisted["trader_runs"][0]["requested_child_study_tag"] == persisted["study_tag"]
    assert persisted["trader_runs"][0]["best_trial_failure_breakdown"]["status"] in {"accepted", "blocked"}
    assert persisted["best_trial_failure_breakdown_summary"]["dominant_business_bucket"] == "accepted"
    assert str((persisted.get("artifacts") or {}).get("algo_overrides_path") or "").endswith("algo_overrides_by_trader.json")
    assert last_payload["batch_id"] == persisted["batch_id"]
    assert last_payload["_pointer_kind"] == "latest_pointer"
    assert last_payload["_pointer_scope"] == "optuna_batch"
    assert last_payload["_pointer_target_id"] == persisted["batch_id"]
    assert last_payload["_pointer_target_path"] == str(summary_path).replace("\\", "/")
    assert isinstance(last_payload["_pointer_written_at_utc"], str)
    assert last_completed_payload["_pointer_scope"] == "optuna_batch_completed"
    assert last_completed_payload["_pointer_target_id"] == persisted["batch_id"]


def test_run_optuna_research_batch_forwards_selection_artifact_from_candidate_order(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")

    def _fake_run_trader_batches(**kwargs):
        base_command = list(kwargs["base_command"])
        assert "--selection-artifact-from-candidate-order" in base_command
        assert (
            base_command[base_command.index("--selection-artifact-from-candidate-order") + 1]
            == "top24top48_holdout4_currentcg_v1"
        )
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
        assert running_manifest["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
        return {
            "effective_max_parallel_traders": 1,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"wave_index": 1, "traders": ["explorer"], "returncodes": {"explorer": 0}}],
            "wall_seconds": 1.0,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "explorer": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="explorer", best_value=0.03, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                }
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["explorer"],
        max_parallel_traders=1,
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=24,
        max_fine_symbols=48,
        base_seed=123,
        symbols=[],
        selection_artifact_from_candidate_order="top24top48_holdout4_currentcg_v1",
        study_tag="explorer_current_pool",
    )

    assert summary["status"] == "completed"
    assert summary["completed_trader_count"] == 1
    assert summary["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
    summary_path = Path(str((summary.get("artifacts") or {}).get("summary_path") or ""))
    manifest_path = Path(str((summary.get("artifacts") or {}).get("manifest_path") or ""))
    persisted_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    persisted_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted_summary["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
    assert persisted_manifest["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"


def test_run_optuna_research_batch_forwards_compare_baseline_metadata(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    baseline_manifest_path = repo_root / "baseline_manifest.json"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")
    baseline_manifest_path.write_text("{\"run_id\":\"rl_explorer_baseline_manual\",\"as_of_date\":\"2026-06-22\"}\n", encoding="utf-8")

    def _fake_run_trader_batches(**kwargs):
        base_command = list(kwargs["base_command"])
        assert base_command[base_command.index("--compare-baseline-run-id") + 1] == "rl_explorer_baseline_manual"
        assert base_command[base_command.index("--compare-baseline-manifest-path") + 1] == str(baseline_manifest_path)
        assert base_command[base_command.index("--compare-baseline-as-of-date") + 1] == "2026-06-22"
        assert base_command[base_command.index("--compare-baseline-source") + 1] == "selection_reuse_control"
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["compare_baseline_run_id"] == "rl_explorer_baseline_manual"
        assert running_manifest["compare_baseline_source"] == "selection_reuse_control"
        return {
            "effective_max_parallel_traders": 1,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"wave_index": 1, "traders": ["explorer"], "returncodes": {"explorer": 0}}],
            "wall_seconds": 1.0,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "explorer": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="explorer", best_value=0.03, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                }
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["explorer"],
        max_parallel_traders=1,
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=24,
        max_fine_symbols=48,
        base_seed=123,
        symbols=[],
        compare_baseline_run_id="rl_explorer_baseline_manual",
        compare_baseline_manifest_path=str(baseline_manifest_path),
        compare_baseline_as_of_date="2026-06-22",
        compare_baseline_source="selection_reuse_control",
        study_tag="explorer_compare_baseline",
    )

    assert summary["compare_baseline_run_id"] == "rl_explorer_baseline_manual"
    assert summary["compare_baseline_manifest_path"] == str(baseline_manifest_path)
    assert summary["compare_baseline_as_of_date"] == "2026-06-22"
    assert summary["compare_baseline_source"] == "selection_reuse_control"
    summary_path = Path(str((summary.get("artifacts") or {}).get("summary_path") or ""))
    manifest_path = Path(str((summary.get("artifacts") or {}).get("manifest_path") or ""))
    persisted_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    persisted_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted_summary["compare_baseline_run_id"] == "rl_explorer_baseline_manual"
    assert persisted_manifest["compare_baseline_source"] == "selection_reuse_control"


def test_run_optuna_research_batch_formal_defaults_follow_schedule_and_persist_resolved_study_tag(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    training_schedule_path = repo_root / "config" / "training_schedule.json"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")
    training_schedule_path.write_text(
        json.dumps(
            {
                "opportunistic": {"max_broad_symbols": 220, "max_fine_symbols": 330},
                "explorer": {"max_broad_symbols": 240, "max_fine_symbols": 360},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", training_schedule_path)

    def _fake_run_trader_batches(**kwargs):
        base_command = list(kwargs["base_command"])
        assert base_command[base_command.index("--max-broad-symbols") + 1] == "240"
        assert base_command[base_command.index("--max-fine-symbols") + 1] == "360"
        resolved_study_tag = base_command[base_command.index("--study-tag") + 1]
        assert resolved_study_tag.startswith("optuna_batch_")
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["study_tag"] == running_summary["batch_id"]
        assert running_summary["max_broad_symbols"] == 240
        assert running_summary["max_fine_symbols"] == 360
        assert running_manifest["study_tag"] == running_summary["batch_id"]
        assert running_manifest["study_tag"] == resolved_study_tag
        return {
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [
                {
                    "wave_index": 1,
                    "traders": ["opportunistic", "explorer"],
                    "returncodes": {"opportunistic": 0, "explorer": 0},
                }
            ],
            "wall_seconds": 1.0,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "opportunistic": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="opportunistic", best_value=0.02, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
                "explorer": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="explorer", best_value=0.03, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["opportunistic", "explorer"],
        max_parallel_traders=2,
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=32,
        stage2_timesteps=16,
        eval_episodes=2,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=0,
        max_fine_symbols=0,
        base_seed=123,
        symbols=[],
    )

    assert summary["study_tag"] == summary["batch_id"]
    assert summary["max_broad_symbols"] == 240
    assert summary["max_fine_symbols"] == 360
    assert all(item["requested_child_study_tag"] == summary["study_tag"] for item in summary["trader_runs"])


def test_run_optuna_research_batch_explicit_param_section_by_trader_overrides_auto_mapping(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(
            {
                "section_targets": {
                    "schedule_overrides_execution_focus_v1": "schedule_overrides",
                    "schedule_overrides_stable_exec_confirm_v1": "schedule_overrides",
                    "schedule_overrides_trend_exec_focus_v1": "schedule_overrides",
                }
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    captured_commands: dict[str, list[str]] = {}

    def _fake_run_trader_batches(**kwargs):
        command_builder = kwargs["command_builder"]
        base_command = list(kwargs["base_command"])
        captured_commands["stable"] = list(command_builder("stable", base_command))
        captured_commands["trend"] = list(command_builder("trend", base_command))
        return {
            "effective_max_parallel_traders": 1,
            "serial_fallback": True,
            "wave_count": 1,
            "waves": [{"wave_index": 1, "traders": ["stable", "trend"], "returncodes": {"stable": 0, "trend": 0}}],
            "wall_seconds": 1.0,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="stable", best_value=0.02, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
                "trend": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="trend", best_value=0.01, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["stable", "trend"],
        max_parallel_traders=1,
        section="schedule_overrides_execution_focus_v1",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=32,
        stage2_timesteps=16,
        eval_episodes=2,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=3,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        param_section_by_trader={"stable": "schedule_overrides_stable_exec_confirm_v1"},
    )

    stable_cmd = captured_commands["stable"]
    trend_cmd = captured_commands["trend"]
    assert stable_cmd[stable_cmd.index("--param-section") + 1] == "schedule_overrides_stable_exec_confirm_v1"
    assert trend_cmd[trend_cmd.index("--param-section") + 1] == "schedule_overrides_trend_exec_focus_v1"
    assert summary["param_section_resolution"]["status"] == "mixed_explicit_and_auto"
    assert (
        summary["param_section_resolution"]["effective_param_section_by_trader"]["stable"]
        == "schedule_overrides_stable_exec_confirm_v1"
    )


def test_run_optuna_research_batch_supports_objective_and_acceptance_overrides_by_trader(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")

    captured_commands: dict[str, list[str]] = {}

    def _fake_run_trader_batches(**kwargs):
        base_command = list(kwargs["base_command"])
        assert base_command[base_command.index("--objective-mode") + 1] == "formal_money_primary_v1"
        assert (
            base_command[base_command.index("--secondary-acceptance-mode") + 1]
            == "formal_quality_guard_v2_wide_v1"
        )
        command_builder = kwargs["command_builder"]
        captured_commands["opportunistic"] = list(command_builder("opportunistic", base_command))
        captured_commands["explorer"] = list(command_builder("explorer", base_command))
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["objective_mode_by_trader"] == {
            "opportunistic": "formal_money_primary_v1",
            "explorer": "formal_money_hold_primary_v1",
        }
        assert running_summary["secondary_acceptance_mode_by_trader"] == {
            "opportunistic": "formal_quality_guard_v2_wide_v1",
            "explorer": "formal_quality_guard_v2",
        }
        assert running_manifest["objective_mode_by_trader"] == running_summary["objective_mode_by_trader"]
        assert (
            running_manifest["secondary_acceptance_mode_by_trader"]
            == running_summary["secondary_acceptance_mode_by_trader"]
        )
        return {
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [
                {
                    "wave_index": 1,
                    "traders": ["opportunistic", "explorer"],
                    "returncodes": {"opportunistic": 0, "explorer": 0},
                }
            ],
            "wall_seconds": 1.0,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "opportunistic": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="opportunistic", best_value=0.02, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
                "explorer": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="explorer", best_value=0.03, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["opportunistic", "explorer"],
        max_parallel_traders=2,
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=32,
        stage2_timesteps=16,
        eval_episodes=2,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=3,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_money_primary_v1",
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
        objective_mode_by_trader={"explorer": "formal_money_hold_primary_v1"},
        secondary_acceptance_mode_by_trader={"explorer": "formal_quality_guard_v2"},
    )

    opportunistic_cmd = captured_commands["opportunistic"]
    explorer_cmd = captured_commands["explorer"]
    assert opportunistic_cmd[opportunistic_cmd.index("--objective-mode") + 1] == "formal_money_primary_v1"
    assert explorer_cmd[explorer_cmd.index("--objective-mode") + 1] == "formal_money_hold_primary_v1"
    assert (
        opportunistic_cmd[opportunistic_cmd.index("--secondary-acceptance-mode") + 1]
        == "formal_quality_guard_v2_wide_v1"
    )
    assert explorer_cmd[explorer_cmd.index("--secondary-acceptance-mode") + 1] == "formal_quality_guard_v2"
    assert summary["objective_mode_by_trader"] == {
        "opportunistic": "formal_money_primary_v1",
        "explorer": "formal_money_hold_primary_v1",
    }
    assert summary["secondary_acceptance_mode_by_trader"] == {
        "opportunistic": "formal_quality_guard_v2_wide_v1",
        "explorer": "formal_quality_guard_v2",
    }
    assert summary["objective_mode_resolution"]["status"] == "explicit_override"
    assert summary["secondary_acceptance_mode_resolution"]["status"] == "explicit_override"


def test_run_optuna_research_batch_auto_applies_trader_specific_execution_focus_sections(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(
            {
                "section_targets": {
                    "schedule_overrides_execution_focus_v1": "schedule_overrides",
                    "schedule_overrides_stable_exec_focus_v1": "schedule_overrides",
                    "schedule_overrides_trend_exec_focus_v1": "schedule_overrides",
                }
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    captured_commands: dict[str, list[str]] = {}

    def _fake_run_trader_batches(**kwargs):
        command_builder = kwargs["command_builder"]
        base_command = list(kwargs["base_command"])
        captured_commands["stable"] = list(command_builder("stable", base_command))
        captured_commands["trend"] = list(command_builder("trend", base_command))
        return {
            "effective_max_parallel_traders": 1,
            "serial_fallback": True,
            "wave_count": 1,
            "waves": [{"wave_index": 1, "traders": ["stable", "trend"], "returncodes": {"stable": 0, "trend": 0}}],
            "wall_seconds": 1.0,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="stable", best_value=0.02, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
                "trend": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="trend", best_value=0.01, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 0.5,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["stable", "trend"],
        max_parallel_traders=1,
        section="schedule_overrides_execution_focus_v1",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=32,
        stage2_timesteps=16,
        eval_episodes=2,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=3,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
    )

    stable_cmd = captured_commands["stable"]
    trend_cmd = captured_commands["trend"]
    assert stable_cmd[stable_cmd.index("--param-section") + 1] == "schedule_overrides_stable_exec_focus_v1"
    assert trend_cmd[trend_cmd.index("--param-section") + 1] == "schedule_overrides_trend_exec_focus_v1"
    assert summary["param_section_resolution"]["status"] == "auto_applied"


def test_run_optuna_research_batch_skip_last_pointer_and_failure_trace(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")

    monkeypatch.setattr(
        m,
        "run_trader_batches",
        lambda **kwargs: {
            "effective_max_parallel_traders": 1,
            "serial_fallback": True,
            "wave_count": 1,
            "waves": [{"wave_index": 1, "traders": ["stable"], "returncodes": {"stable": 1}}],
            "wall_seconds": 1.2,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 1,
                    "stdout": "",
                    "stderr": "training_failed",
                    "wall_seconds": 1.2,
                }
            },
        },
    )

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["stable"],
        max_parallel_traders=1,
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        write_last_pointer=False,
    )

    assert summary["status"] == "failed"
    assert summary["failed_trader_count"] == 1
    assert summary["trader_runs"][0]["stdout_parse_ok"] is False
    assert "pandera_readonly_alerts.jsonl" in "\n".join(summary["followup_hints"])
    assert Path(str(summary["artifacts"]["last_path"])).exists() is False
    assert Path(str(summary["artifacts"]["last_completed_path"])).exists() is False
    assert Path(str(summary["trader_runs"][0]["stderr_path"])).read_text(encoding="utf-8") == "training_failed"


def test_extract_trader_run_rejects_zero_trial_child_runtime_error(tmp_path: Path) -> None:
    child_summary = _child_summary(trader="explorer", best_value=0.0, aligned=False)
    child_summary["completed_trial_count"] = 0
    child_summary["failed_trial_count"] = 1
    child_summary["caught_error"] = "UnifiedDataManagerFactory 未初始化"

    out = m._extract_trader_run(
        trader_type="explorer",
        result={"returncode": 0, "stdout": json.dumps(child_summary, ensure_ascii=False), "stderr": ""},
        logs_root=tmp_path,
    )

    assert out["status"] == "failed"
    assert out["reported_child_status"] == "completed"
    assert out["terminal_failure_reason"] == "child_caught_error"


def test_run_optuna_research_batch_supports_candidate_file_overrides(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")

    global_candidate = (repo_root / "global_candidate.json").resolve().as_posix()
    stable_candidate = (repo_root / "stable_candidate.json").resolve().as_posix()
    trend_candidate = (repo_root / "trend_candidate.json").resolve().as_posix()

    def _fake_run_trader_batches(**kwargs):
        base_command = list(kwargs["base_command"])
        assert base_command[base_command.index("--candidate-file") + 1] == global_candidate
        command_builder = kwargs["command_builder"]
        stable_command = command_builder("stable", base_command)
        trend_command = command_builder("trend", base_command)
        explorer_command = command_builder("explorer", base_command)
        assert stable_command[stable_command.index("--candidate-file") + 1] == stable_candidate
        assert trend_command[trend_command.index("--candidate-file") + 1] == trend_candidate
        assert explorer_command[explorer_command.index("--candidate-file") + 1] == global_candidate
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["candidate_file"] == global_candidate
        assert running_summary["candidate_file_by_trader"] == {
            "stable": stable_candidate,
            "trend": trend_candidate,
        }
        assert running_manifest["candidate_file"] == global_candidate
        assert running_manifest["candidate_file_by_trader"] == {
            "stable": stable_candidate,
            "trend": trend_candidate,
        }
        return {
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 2,
            "waves": [
                {"wave_index": 1, "traders": ["stable", "trend"], "returncodes": {"stable": 0, "trend": 0}},
                {"wave_index": 2, "traders": ["explorer"], "returncodes": {"explorer": 0}},
            ],
            "wall_seconds": 6.5,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="stable", best_value=0.11, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 2.0,
                },
                "trend": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="trend", best_value=0.07, aligned=False), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 2.1,
                },
                "explorer": {
                    "returncode": 0,
                    "stdout": json.dumps(_child_summary(trader="explorer", best_value=0.09, aligned=True), ensure_ascii=False),
                    "stderr": "",
                    "wall_seconds": 2.4,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["stable", "trend", "explorer"],
        max_parallel_traders=2,
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        candidate_file=global_candidate,
        candidate_file_by_trader={
            "stable": stable_candidate,
            "trend": trend_candidate,
        },
    )

    assert summary["candidate_file"] == global_candidate
    assert summary["candidate_file_by_trader"] == {
        "stable": stable_candidate,
        "trend": trend_candidate,
    }


def test_run_optuna_research_batch_supports_selection_artifact_overrides(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_path = repo_root / "config" / "optuna_research_config.json"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    runtime_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")

    global_selection = (repo_root / "global_selection_symbols.json").resolve().as_posix()
    stable_selection = (repo_root / "stable_selection_symbols.json").resolve().as_posix()
    trend_selection = (repo_root / "trend_selection_symbols.json").resolve().as_posix()

    def _fake_run_trader_batches(**kwargs):
        base_command = list(kwargs["base_command"])
        assert base_command[base_command.index("--selection-artifact-path") + 1] == global_selection
        command_builder = kwargs["command_builder"]
        stable_command = command_builder("stable", base_command)
        trend_command = command_builder("trend", base_command)
        explorer_command = command_builder("explorer", base_command)
        assert stable_command[stable_command.index("--selection-artifact-path") + 1] == stable_selection
        assert trend_command[trend_command.index("--selection-artifact-path") + 1] == trend_selection
        assert explorer_command[explorer_command.index("--selection-artifact-path") + 1] == global_selection
        batch_dirs = list((runtime_root / "experiments" / "optuna_batch").glob("optuna_batch_*"))
        assert len(batch_dirs) == 1
        running_summary = json.loads((batch_dirs[0] / "summary.json").read_text(encoding="utf-8"))
        running_manifest = json.loads((batch_dirs[0] / "manifest.json").read_text(encoding="utf-8"))
        assert running_summary["selection_artifact_path"] == global_selection
        assert running_summary["selection_artifact_path_by_trader"] == {
            "stable": stable_selection,
            "trend": trend_selection,
        }
        assert running_manifest["selection_artifact_path"] == global_selection
        assert running_manifest["selection_artifact_path_by_trader"] == {
            "stable": stable_selection,
            "trend": trend_selection,
        }
        return {
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 2,
            "waves": [
                {"wave_index": 1, "traders": ["stable", "trend"], "returncodes": {"stable": 0, "trend": 0}},
                {"wave_index": 2, "traders": ["explorer"], "returncodes": {"explorer": 0}},
            ],
            "wall_seconds": 6.5,
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "stdout": json.dumps(
                        _child_summary(
                            trader="stable",
                            best_value=0.11,
                            aligned=True,
                            selection_artifact_path=stable_selection,
                        ),
                        ensure_ascii=False,
                    ),
                    "stderr": "",
                    "wall_seconds": 2.0,
                },
                "trend": {
                    "returncode": 0,
                    "stdout": json.dumps(
                        _child_summary(
                            trader="trend",
                            best_value=0.07,
                            aligned=False,
                            selection_artifact_path=trend_selection,
                        ),
                        ensure_ascii=False,
                    ),
                    "stderr": "",
                    "wall_seconds": 2.1,
                },
                "explorer": {
                    "returncode": 0,
                    "stdout": json.dumps(
                        _child_summary(
                            trader="explorer",
                            best_value=0.09,
                            aligned=True,
                            selection_artifact_path=global_selection,
                        ),
                        ensure_ascii=False,
                    ),
                    "stderr": "",
                    "wall_seconds": 2.4,
                },
            },
        }

    monkeypatch.setattr(m, "run_trader_batches", _fake_run_trader_batches)

    summary = m.run_optuna_research_batch(
        config_path=config_path,
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_types=["stable", "trend", "explorer"],
        max_parallel_traders=2,
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        selection_artifact_path=global_selection,
        selection_artifact_path_by_trader={
            "stable": stable_selection,
            "trend": trend_selection,
        },
    )

    assert summary["selection_artifact_path"] == global_selection
    assert summary["selection_artifact_path_by_trader"] == {
        "stable": stable_selection,
        "trend": trend_selection,
        "explorer": global_selection,
    }


def test_main_supports_batch_json_output(monkeypatch, capsys) -> None:
    payload = {
        "status": "completed",
        "batch_id": "optuna_batch_demo",
        "completed_trader_count": 4,
        "failed_trader_count": 0,
        "artifacts": {"summary_path": "/tmp/demo/summary.json"},
    }
    monkeypatch.setattr(m, "run_optuna_research_batch", lambda **kwargs: payload)
    monkeypatch.setattr("sys.argv", ["run_optuna_research_batch.py", "--json"])

    rc = m.main()
    out = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert out["batch_id"] == "optuna_batch_demo"


def test_main_rejects_zero_trials_before_child_processes(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["run_optuna_research_batch.py", "--n-trials", "0"])

    with pytest.raises(SystemExit) as exc_info:
        m.main()

    assert isinstance(exc_info.value.code, int)
    assert exc_info.value.code == 2

"""
文件路径：tests/unit/zui/test_optional_capabilities_data_service.py
文件名：test_optional_capabilities_data_service.py
文件职责：
- 验证外挂能力看板数据服务会汇总 capability status、最近一次 RL Optuna/LGBM Optuna/QuantStats 产物与 Pandera 告警摘要；
- 确保页面只读读取既有产物，不依赖正式主链写入。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TypeGuard

from tests.fixtures.common import write_json_test_file as _write_json
from zui.services import optional_capabilities_data_service as _service
from zui.services.optional_capabilities_data_service import build_optional_capabilities_view_model


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(_is_json_dict(row) for row in value)


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert _is_json_rows(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def _json_string(parent: Mapping[str, object], key: str) -> str:
    value = parent[key]
    assert isinstance(value, str)
    return value


def test_optuna_batch_alignment_reads_legacy_report_copy_but_stays_fail_closed_without_manifest(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    pointer_path = runtime_root / "experiments" / "optuna_batch" / "optuna_batch_last_completed.json"
    legacy_summary = (
        "/app/runtime_data/experiments/optuna/"
        "optuna_stable_legacy_20260708/summary.json"
    )
    report_copy = repo_root / "reports" / "research" / "optuna" / "optuna_stable_legacy_20260708" / "summary.json"
    _write_json(
        pointer_path,
        {
            "status": "completed",
            "batch_id": "optuna_batch_legacy",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "completed_trader_count": 4,
            "failed_trader_count": 0,
            "artifacts": {
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_legacy/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_legacy/manifest.json",
            },
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "summary_path": legacy_summary,
                }
            ],
        },
    )
    _write_json(
        report_copy,
        {
            "best_trial": {
                "training_manifest_path": "/app/runtime_data/experiments/optuna/optuna_stable_legacy_20260708/missing/manifest.json"
            }
        },
    )

    view = _service._build_latest_optuna_batch_summary(  # noqa: SLF001
        runtime_root,
        repo_root=repo_root,
        pointer_name="optuna_batch_last_completed.json",
        pointer_kind="last_completed_batch",
    )

    row = _json_rows(_json_object(view, "diagnostics"), "incumbent_alignment_rows")[0]
    assert row["status"] == "missing_training_manifest"
    assert row["child_summary_path"] == legacy_summary
    assert _json_string(row, "resolved_child_summary_path").endswith(
        "reports/research/optuna/optuna_stable_legacy_20260708/summary.json"
    )


def test_optuna_batch_alignment_resolves_matching_canonical_training_manifest(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    run_id = "rl_stable_demo_20260708"
    orphaned_path = (
        "/app/runtime_data/experiments/optuna/optuna_stable_demo/"
        "trial_runtime/trial_000/training_runs/rl_stable_demo_20260708/manifest.json"
    )
    canonical_path = runtime_root / "training_runs" / run_id / "manifest.json"
    _write_json(
        canonical_path,
        {
            "run_id": run_id,
            "trader_type": "stable",
            "status": "completed",
            "metadata": {
                "model_compatibility_signature": {
                    "feature_set_id": "fs_demo",
                }
            },
        },
    )

    out = _service._build_rl_optuna_incumbent_alignment(  # noqa: SLF001
        runtime_root=runtime_root,
        trader_type="stable",
        training_manifest_path=orphaned_path,
        repo_root=repo_root,
    )

    assert out["status"] == "missing_registry_entry"
    assert out["training_manifest_path"] == orphaned_path
    assert _json_string(out, "resolved_training_manifest_path").endswith(
        f"runtime_data/training_runs/{run_id}/manifest.json"
    )


def test_optuna_batch_alignment_rejects_canonical_manifest_with_wrong_trader(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    run_id = "rl_trend_demo_20260708"
    orphaned_path = (
        "/app/runtime_data/experiments/optuna/optuna_stable_demo/"
        "trial_runtime/trial_000/training_runs/rl_trend_demo_20260708/manifest.json"
    )
    _write_json(
        runtime_root / "training_runs" / run_id / "manifest.json",
        {"run_id": run_id, "trader_type": "trend", "status": "completed"},
    )

    out = _service._build_rl_optuna_incumbent_alignment(  # noqa: SLF001
        runtime_root=runtime_root,
        trader_type="stable",
        training_manifest_path=orphaned_path,
        repo_root=repo_root,
    )

    assert out["status"] == "missing_training_manifest"
    assert out["resolved_training_manifest_path"] == ""


def test_build_optional_capabilities_view_model_reads_latest_artifacts(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    optuna_batch_last = runtime_root / "experiments" / "optuna_batch" / "optuna_batch_last.json"
    optuna_batch_last_completed = runtime_root / "experiments" / "optuna_batch" / "optuna_batch_last_completed.json"
    optuna_last = runtime_root / "research" / "optuna" / "optuna_research_last.json"
    optuna_lgbm_last = runtime_root / "experiments" / "optuna_lgbm" / "optuna_lgbm_research_last.json"
    quantstats_last = runtime_root / "experiments" / "quantstats" / "quantstats_readonly_last.json"
    readiness_last = runtime_root / "tmp" / "rl_optuna_batch_readiness.json"
    rl_registry_path = runtime_root / "trader_rl_incumbent_registry.json"
    optuna_manifest = (
        runtime_root
        / "research"
        / "optuna"
        / "s_demo_stable"
        / "t000"
        / "training_runs"
        / "demo"
        / "manifest.json"
    )
    optuna_batch_stable_summary = runtime_root / "research" / "optuna" / "s_batch_stable" / "summary.json"
    optuna_batch_stable_manifest = (
        runtime_root
        / "research"
        / "optuna"
        / "s_batch_stable"
        / "t000"
        / "training_runs"
        / "stable_demo"
        / "manifest.json"
    )
    optuna_batch_trend_summary = runtime_root / "research" / "optuna" / "s_batch_trend" / "summary.json"
    optuna_batch_trend_manifest = (
        runtime_root
        / "research"
        / "optuna"
        / "s_batch_trend"
        / "t000"
        / "training_runs"
        / "trend_demo"
        / "manifest.json"
    )
    optuna_manifest_container_path = "/app/runtime_data/research/optuna/s_demo_stable/t000/training_runs/demo/manifest.json"
    optuna_batch_stable_summary_container_path = "/app/runtime_data/research/optuna/s_batch_stable/summary.json"
    optuna_batch_stable_manifest_container_path = "/app/runtime_data/research/optuna/s_batch_stable/t000/training_runs/stable_demo/manifest.json"
    optuna_batch_trend_summary_container_path = "/app/runtime_data/research/optuna/s_batch_trend/summary.json"
    optuna_batch_trend_manifest_container_path = "/app/runtime_data/research/optuna/s_batch_trend/t000/training_runs/trend_demo/manifest.json"
    lgbm_training_manifest = (
        runtime_root
        / "experiments"
        / "optuna_lgbm"
        / "optuna_lgbm_stable_demo"
        / "trial_runtime"
        / "trial_000"
        / "runtime_data"
        / "stock_selection_lgbm_ranker"
        / "2026-06-03_lgbm_ranker_manifest__optuna_lgbm_stable_demo__trial_000.json"
    )

    _write_json(
        rl_registry_path,
        {
            "schema_version": 1,
            "updated_at_utc": "2026-06-03T00:40:00+00:00",
            "incumbents": {
                "stable": {
                    "artifact_id": "formal_stable_incumbent",
                    "as_of_date": "2026-06-02",
                    "signature": {
                        "trader_type": "stable",
                        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                        "feature_set_id": "fs_v1",
                        "observation_feature_count": 597,
                        "env_family": "seat_portfolio_v1",
                        "seat_symbol_count": 8,
                        "action_space_family": "continuous_target_position",
                        "action_space_version": "v1",
                        "action_space_projection_mode": "target_position_ratio_v1",
                        "policy_arch": "MlpPolicy",
                        "algo": "PPO",
                    },
                },
                "trend": {
                    "artifact_id": "formal_trend_incumbent",
                    "as_of_date": "2026-06-02",
                    "signature": {
                        "trader_type": "trend",
                        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                        "feature_set_id": "fs_v1",
                        "observation_feature_count": 597,
                        "env_family": "seat_portfolio_v1",
                        "seat_symbol_count": 8,
                        "action_space_family": "continuous_target_position",
                        "action_space_version": "v1",
                        "action_space_projection_mode": "target_position_ratio_v1",
                        "policy_arch": "MlpPolicy",
                        "algo": "PPO",
                    },
                },
            },
        },
    )
    _write_json(
        readiness_last,
        {
            "status": "not_ready",
            "generated_at_utc": "2026-06-03T01:08:00+00:00",
            "readiness_batch_source": "last_completed_batch",
            "latest_optuna_batch": {
                "batch_id": "optuna_batch_rl_demo",
            },
            "last_completed_optuna_batch": {
                "batch_id": "optuna_batch_rl_demo_completed",
                "status": "completed",
            },
            "batch_used_for_readiness": {
                "batch_id": "optuna_batch_rl_demo_completed",
                "status": "completed",
            },
            "scheduler_iofast_scan": {
                "status": "busy",
                "conflicting_processes": ["python -m tools.run_fair25d_local_intent_shadow_attribution"],
            },
            "blockers": [
                "scheduler_iofast_busy_with_conflicting_tasks",
                "rl_optuna_alignment_not_ready:stable:status=registry_signature_mismatch:mismatch_keys=feature_set_id,observation_feature_count",
            ],
            "warnings": [],
        },
    )
    _write_json(
        optuna_batch_last,
        {
            "status": "completed",
            "batch_id": "optuna_batch_rl_demo",
            "trace_id": "optuna_batch_rl_demo:abcd1234",
            "request_fingerprint": "abcd1234",
            "study_tag": "rl_batch",
            "trader_types": ["stable", "trend"],
            "completed_trader_count": 2,
            "failed_trader_count": 0,
            "objective_mode": "formal_delta_anchor_v1",
            "secondary_acceptance_mode": "holding_drawdown_guard_v1",
            "schedule_mode": "smoke",
            "n_trials_requested": 3,
            "window_days": 80,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 2,
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "generated_at_utc": "2026-06-03T00:58:00+00:00",
            "aggregate": {
                "aligned_best_trial_count": 1,
                "quality_gate_passed_count": 1,
            },
            "artifacts": {
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo/manifest.json",
                "report_summary_path": "reports/research/optuna_batch/optuna_batch_rl_demo/summary.json",
            },
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "summary_path": optuna_batch_stable_summary_container_path,
                    "best_value": 0.11,
                    "holding_alignment_status": "aligned",
                    "best_trial_selection_reason": "secondary_acceptance_preferred",
                },
                {
                    "trader_type": "trend",
                    "returncode": 0,
                    "summary_path": optuna_batch_trend_summary_container_path,
                    "best_value": 0.07,
                    "holding_alignment_status": "shorter_than_style_band",
                    "best_trial_selection_reason": "objective_only_no_secondary_acceptance_pass",
                },
            ],
        },
    )
    _write_json(
        optuna_batch_last_completed,
        {
            "status": "completed",
            "batch_id": "optuna_batch_rl_demo_completed",
            "trace_id": "optuna_batch_rl_demo_completed:efgh5678",
            "request_fingerprint": "efgh5678",
            "study_tag": "rl_batch_completed",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "completed_trader_count": 4,
            "failed_trader_count": 0,
            "generated_at_utc": "2026-06-03T00:59:00+00:00",
            "aggregate": {
                "aligned_best_trial_count": 1,
                "quality_gate_passed_count": 1,
            },
            "artifacts": {
                "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo_completed/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo_completed/manifest.json",
                "report_summary_path": "reports/research/optuna_batch/optuna_batch_rl_demo_completed/summary.json",
            },
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "summary_path": optuna_batch_stable_summary_container_path,
                    "best_value": 0.11,
                    "holding_alignment_status": "aligned",
                    "best_trial_selection_reason": "secondary_acceptance_preferred",
                },
                {
                    "trader_type": "trend",
                    "returncode": 0,
                    "summary_path": optuna_batch_trend_summary_container_path,
                    "best_value": 0.07,
                    "holding_alignment_status": "shorter_than_style_band",
                    "best_trial_selection_reason": "objective_only_no_secondary_acceptance_pass",
                },
            ],
        },
    )
    _write_json(
        optuna_batch_stable_summary,
        {
            "best_trial": {
                "training_manifest_path": optuna_batch_stable_manifest_container_path,
            }
        },
    )
    _write_json(
        optuna_batch_trend_summary,
        {
            "best_trial": {
                "training_manifest_path": optuna_batch_trend_manifest_container_path,
            }
        },
    )
    _write_json(
        optuna_last,
        {
            "status": "completed",
            "study_id": "optuna_stable_demo",
            "trader_type": "stable",
            "direction": "maximize",
            "param_section": "ppo_train_config",
            "objective_mode": "formal_delta_anchor_v1",
            "secondary_acceptance_mode": "holding_drawdown_guard_v1",
            "study_tag": "rl_band",
            "write_last_pointer": True,
            "schedule_mode": "smoke",
            "window_days": 80,
            "stage1_timesteps": 8,
            "stage2_timesteps": 4,
            "eval_episodes": 1,
            "symbols": ["000001.SZ", "000002.SZ"],
            "completed_trial_count": 2,
            "failed_trial_count": 0,
            "best_value": 1.23,
            "best_params": {"learning_rate": 0.0003},
            "generated_at_utc": "2026-06-03T01:00:00+00:00",
            "artifacts": {
                "summary_path": "runtime_data/research/optuna/s_demo_stable/summary.json",
                "manifest_path": "runtime_data/research/optuna/s_demo_stable/manifest.json",
                "trials_path": "runtime_data/research/optuna/s_demo_stable/trials.json",
                "report_summary_path": "reports/research/optuna/optuna_stable_demo/summary.json",
            },
            "best_trial": {
                "status": "completed",
                "objective_source": "manifest.metrics.compare.promotion_decision.challenger_compare_summary.rolling_20d_profitability_after_fee_p50",
                "quality_gate_passed": False,
                "evidence_gate_passed": True,
                "training_mode": "smoke_precheck",
                "training_manifest_path": optuna_manifest_container_path,
                "secondary_acceptance": {
                    "status": "aligned",
                    "accepted": True,
                },
                "holding_alignment": {
                    "status": "aligned",
                    "primary_style_band": "band_20d",
                    "position_holding_days_p50": 20.0,
                    "position_holding_days_mean": 20.5,
                },
            },
        },
    )
    _write_json(
        optuna_manifest,
        {
            "metadata": {
                "incumbent_candidate_source": "registry_signature_mismatch_fallback_best_eligible",
                    "seeded_incumbent_registry_path": str(runtime_root / "research" / "optuna" / "s_demo_stable" / "t000" / "trader_rl_incumbent_registry.json"),
                "schedule_source": "training_schedule.json",
                "model_compatibility_signature": {
                    "trader_type": "stable",
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                    "feature_set_id": "fs_v2",
                    "observation_feature_count": 603,
                    "env_family": "seat_portfolio_v1",
                    "seat_symbol_count": 8,
                    "action_space_family": "continuous_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "policy_arch": "MlpPolicy",
                    "algo": "PPO",
                },
            }
        },
    )
    _write_json(
        optuna_batch_stable_manifest,
        {
            "metadata": {
                "incumbent_candidate_source": "registry",
                "schedule_source": "training_schedule.json",
                "model_compatibility_signature": {
                    "trader_type": "stable",
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                    "feature_set_id": "fs_v1",
                    "observation_feature_count": 597,
                    "env_family": "seat_portfolio_v1",
                    "seat_symbol_count": 8,
                    "action_space_family": "continuous_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "policy_arch": "MlpPolicy",
                    "algo": "PPO",
                },
            }
        },
    )
    _write_json(
        optuna_batch_trend_manifest,
        {
            "metadata": {
                "incumbent_candidate_source": "registry_signature_mismatch_fallback_best_eligible",
                "schedule_source": "training_schedule.json",
                "model_compatibility_signature": {
                    "trader_type": "trend",
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                    "feature_set_id": "fs_v2",
                    "observation_feature_count": 597,
                    "env_family": "seat_portfolio_v1",
                    "seat_symbol_count": 8,
                    "action_space_family": "continuous_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "policy_arch": "MlpPolicy",
                    "algo": "PPO",
                },
            }
        },
    )
    _write_json(
        optuna_lgbm_last,
        {
            "status": "completed",
            "study_id": "optuna_lgbm_stable_demo",
            "trader_types": ["stable"],
            "as_of_date": "2026-06-03",
            "param_section": "ranker_train_config",
            "objective_mode": "val_ndcg10_primary_v1",
            "secondary_acceptance_mode": "bend_proxy_v1",
            "study_tag": "lgbm_band",
            "write_last_pointer": True,
            "smoke_profile": "readonly_minimal",
            "train_window_months": 7,
            "val_window_months": 2,
            "test_window_months": 1,
            "completed_trial_count": 2,
            "failed_trial_count": 0,
            "best_value": 0.66,
            "best_params": {"learning_rate": 0.03, "num_leaves": 31},
            "generated_at_utc": "2026-06-03T01:03:00+00:00",
            "artifacts": {
                "summary_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/summary.json",
                "manifest_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/manifest.json",
                "trials_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/trials.json",
                "report_summary_path": "reports/research/optuna_lgbm/optuna_lgbm_stable_demo/summary.json",
            },
            "best_trial": {
                "status": "completed",
                "objective_source": "models[].ranking_metrics.val_ndcg@10_mean",
                "manifest_path": str(lgbm_training_manifest),
                "runtime_dir": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/trial_runtime/trial_000/runtime_data",
                "secondary_acceptance": {
                    "status": "primary_anchor_positive",
                    "overall_primary_anchor_mean": 0.031,
                    "support_positive_count": 2,
                    "support_available_count": 2,
                },
            },
        },
    )
    _write_json(
        lgbm_training_manifest,
        {
            "models": [
                {
                    "trader_type": "stable",
                    "train_group_count": 6,
                    "val_group_count": 13,
                    "test_group_count": 0,
                }
            ],
            "dataset_stats_by_trader": {
                "stable": {
                    "splits": {"train": 6, "val": 13, "test": 0},
                    "dropped_groups": {"purged": 28, "too_small": 43},
                }
            },
        },
    )
    _write_json(
        quantstats_last,
        {
            "status": "completed",
            "report_id": "quantstats_demo",
            "source_report_path": "runtime_data/trading_plan_offline_eval_last.json",
            "result_key": "default__60",
            "section": "candidate",
            "returns_source": "raw.daily_returns",
            "returns_count": 3,
            "start_date": "2026-01-06",
            "end_date": "2026-01-10",
            "generated_at_utc": "2026-06-03T01:05:00+00:00",
            "artifacts": {
                "html_path": "reports/research/quantstats/quantstats_demo/tear_sheet.html",
                "summary_path": "runtime_data/experiments/quantstats/quantstats_demo/summary.json",
                "manifest_path": "runtime_data/experiments/quantstats/quantstats_demo/manifest.json",
                "report_summary_path": "reports/research/quantstats/quantstats_demo/summary.json",
            },
        },
    )

    monkeypatch.setattr(
        "zui.services.optional_capabilities_data_service.build_capability_status",
        lambda **kwargs: {
            "generated_at_utc": "2026-06-03T01:10:00+00:00",
            "legacy_hpo_audit": {
                "status": "retired_entrypoint",
                "guidance": "旧 HPO 已退役",
                "facts": {
                    "cli_entrypoint_exists": True,
                    "retired_marker_detected": True,
                    "hpo_config_declared": True,
                    "hpo_config_merged_into_unified_config": True,
                    "optuna_declared_in_requirements": True,
                },
                "classification": {
                    "still_referenced": ["app.py CLI 暴露仍在"],
                    "retired_but_retained": ["旧入口已改成 fail-fast"],
                    "retained_for_research_reuse": ["config/optuna_research_config.json 仅供 Optuna research 复用"],
                },
                "physical_delete_candidates": {
                    "keep_for_research_reuse": ["hpo_settings.direction 继续保留"],
                    "keep_as_retired_compat_surface": ["旧 CLI 当前仍是兼容面"],
                    "candidate_config_field_cleanup": ["param_space.env_config 可列为删除候选"],
                    "candidate_cli_cleanup_after_confirmation": ["--generate-strategy 确认无人依赖后可删"],
                },
            },
            "capabilities": [
                {
                    "capability_id": "pandera_dataframe_validation",
                    "status": "available",
                    "default_enabled": True,
                    "current_effective_enabled": True,
                    "dependency_declared": True,
                    "dependency_available": True,
                    "newcomer_hint": "先看 Pandera 告警",
                },
                {
                    "capability_id": "optuna_research_hpo",
                    "status": "available_research_only",
                    "default_enabled": False,
                    "current_effective_enabled": False,
                    "dependency_declared": True,
                    "dependency_available": True,
                    "newcomer_hint": "先看旧 HPO 审计",
                },
                {
                    "capability_id": "optuna_lgbm_research_hpo",
                    "status": "available_research_only",
                    "default_enabled": False,
                    "current_effective_enabled": False,
                    "dependency_declared": True,
                    "dependency_available": True,
                    "newcomer_hint": "先看 LGBM Optuna 研究摘要与 research-only runner",
                },
            ],
        },
    )
    monkeypatch.setattr(
        "zui.services.optional_capabilities_data_service.summarize_pandera_alerts",
        lambda **kwargs: {
            "status": "ok",
            "path": "runtime_data/tmp/pandera_readonly_alerts.jsonl",
            "entry_count": 2,
            "invalid_json_lines": 0,
            "latest_created_at_utc": "2026-06-03T01:12:00+00:00",
            "recent_entries": [
                {
                    "created_at_utc": "2026-06-03T01:12:00+00:00",
                    "source": "demo.source",
                    "data_type": "stock_ohlcv",
                    "issue_count": 1,
                    "first_issue_message": "Pandera schema 校验失败：close",
                }
            ],
        },
    )

    out = build_optional_capabilities_view_model(repo_root=repo_root, runtime_root=runtime_root)

    assert out["status"] == "ok"
    legacy_hpo = _json_object(out, "legacy_hpo")
    assert legacy_hpo["status"] == "retired_entrypoint"
    assert legacy_hpo["physical_delete_keep_for_research_reuse"] == ["hpo_settings.direction 继续保留"]
    assert legacy_hpo["physical_delete_candidate_config_field_cleanup"] == ["param_space.env_config 可列为删除候选"]
    readiness = _json_object(out, "rl_optuna_batch_readiness")
    assert readiness["status"] == "not_ready"
    assert readiness["readiness_batch_source"] == "last_completed_batch"
    assert _json_object(readiness, "scheduler_iofast_scan")["status"] == "busy"
    assert _json_object(readiness, "last_completed_optuna_batch")["batch_id"] == "optuna_batch_rl_demo_completed"
    assert _json_object(readiness, "batch_used_for_readiness")["batch_id"] == "optuna_batch_rl_demo_completed"
    assert "scheduler_iofast_busy_with_conflicting_tasks" in _json_string_list(readiness, "blockers")
    optuna_batch_latest_view = _json_object(out, "optuna_batch_latest")
    assert optuna_batch_latest_view["batch_id"] == "optuna_batch_rl_demo"
    assert optuna_batch_latest_view["request_fingerprint"] == "abcd1234"
    optuna_batch_last_completed_view = _json_object(out, "optuna_batch_last_completed")
    assert optuna_batch_last_completed_view["batch_id"] == "optuna_batch_rl_demo_completed"
    assert optuna_batch_last_completed_view["request_fingerprint"] == "efgh5678"
    optuna_batch_diagnostics = _json_object(optuna_batch_latest_view, "diagnostics")
    assert optuna_batch_diagnostics["effective_max_parallel_traders"] == 2
    assert optuna_batch_diagnostics["aligned_best_trial_count"] == 1
    assert optuna_batch_diagnostics["registry_aligned_trader_count"] == 1
    assert optuna_batch_diagnostics["signature_aligned_trader_count"] == 1
    optuna_latest = _json_object(out, "optuna_latest")
    assert optuna_latest["study_id"] == "optuna_stable_demo"
    optuna_lgbm_latest = _json_object(out, "optuna_lgbm_latest")
    assert optuna_lgbm_latest["study_id"] == "optuna_lgbm_stable_demo"
    assert _json_object(optuna_lgbm_latest, "best_params")["num_leaves"] == 31
    optuna_lgbm_diagnostics = _json_object(optuna_lgbm_latest, "diagnostics")
    assert optuna_lgbm_diagnostics["window_signature"] == "7/2/1"
    assert optuna_lgbm_diagnostics["objective_mode"] == "val_ndcg10_primary_v1"
    assert optuna_lgbm_diagnostics["secondary_acceptance_mode"] == "bend_proxy_v1"
    assert optuna_lgbm_diagnostics["secondary_acceptance_status"] == "primary_anchor_positive"

    assert optuna_lgbm_diagnostics["secondary_acceptance_primary_mean"] == 0.031
    assert optuna_lgbm_diagnostics["train_group_count"] == 6
    assert optuna_lgbm_diagnostics["val_group_count"] == 13
    assert optuna_latest["completed_trial_count"] == 2
    optuna_diagnostics = _json_object(optuna_latest, "diagnostics")
    assert optuna_diagnostics["schedule_mode"] == "smoke"
    assert optuna_diagnostics["symbol_count"] == 2
    assert optuna_diagnostics["objective_mode"] == "formal_delta_anchor_v1"
    assert optuna_diagnostics["secondary_acceptance_mode"] == "holding_drawdown_guard_v1"
    assert optuna_diagnostics["secondary_acceptance_status"] == "aligned"
    assert optuna_diagnostics["holding_alignment_status"] == "aligned"
    incumbent_alignment = _json_object(optuna_diagnostics, "incumbent_alignment")
    assert incumbent_alignment["status"] == "registry_signature_mismatch"
    assert incumbent_alignment["mismatch_keys"] == [
        "feature_set_id",
        "observation_feature_count",
    ]
    batch_alignment_rows = _json_rows(optuna_batch_diagnostics, "incumbent_alignment_rows")
    assert batch_alignment_rows[0]["status"] == "aligned_to_registry"
    assert batch_alignment_rows[1]["status"] == "registry_signature_mismatch"
    assert batch_alignment_rows[1]["mismatch_keys"] == ["feature_set_id"]
    quantstats_latest = _json_object(out, "quantstats_latest")
    assert quantstats_latest["report_id"] == "quantstats_demo"
    html_path = quantstats_latest["html_path"]
    assert isinstance(html_path, str)
    assert html_path.endswith("tear_sheet.html")
    assert _json_object(out, "pandera_alert_summary")["entry_count"] == 2
    capability_rows = _json_rows(out, "capability_rows")
    assert capability_rows[0]["能力"] == "pandera_dataframe_validation"
    assert capability_rows[1]["默认启用"] == "否"
    assert capability_rows[2]["能力"] == "optuna_lgbm_research_hpo"


def test_build_optional_capabilities_view_model_can_skip_full_capability_audit(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"

    def fail_if_called(**kwargs):
        raise AssertionError("full capability audit should be skipped")

    monkeypatch.setattr(_service, "build_capability_status", fail_if_called)

    out = build_optional_capabilities_view_model(
        repo_root=repo_root,
        runtime_root=runtime_root,
        include_capability_status=False,
    )

    assert out["status"] == "ok"
    assert out["capability_status"] == {}
    assert out["capability_rows"] == []


def test_build_rl_optuna_incumbent_alignment_marks_disabled_by_metadata_with_matching_signature_as_research_isolated(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    registry_path = runtime_root / "trader_rl_incumbent_registry.json"
    manifest_path = runtime_root / "experiments" / "optuna" / "optuna_demo" / "trial_runtime" / "trial_000" / "training_runs" / "demo" / "manifest.json"

    _write_json(
        registry_path,
        {
            "schema_version": 1,
            "incumbents": {
                "opportunistic": {
                    "artifact_id": "formal_opportunistic_incumbent",
                    "as_of_date": "2026-06-22",
                    "signature": {
                        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                        "feature_set_id": "fs_v1",
                        "observation_feature_count": 597,
                        "env_family": "seat_portfolio_v1",
                        "seat_symbol_count": 8,
                        "action_space_family": "continuous_target_position",
                        "action_space_version": "v1",
                        "action_space_projection_mode": "target_position_ratio_v1",
                        "policy_arch": "MlpPolicy",
                        "algo": "PPO",
                    },
                }
            },
        },
    )
    _write_json(
        manifest_path,
        {
            "metadata": {
                "incumbent_candidate_source": "disabled_by_metadata",
                "schedule_source": "training_schedule.json",
                "model_compatibility_signature": {
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                    "feature_set_id": "fs_v1",
                    "observation_feature_count": 597,
                    "env_family": "seat_portfolio_v1",
                    "seat_symbol_count": 8,
                    "action_space_family": "continuous_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "policy_arch": "MlpPolicy",
                    "algo": "PPO",
                },
            }
        },
    )

    from zui.services.optional_capabilities_data_service import _build_rl_optuna_incumbent_alignment

    out = _build_rl_optuna_incumbent_alignment(
        runtime_root=runtime_root,
        trader_type="opportunistic",
        training_manifest_path=str(manifest_path),
        repo_root=repo_root,
    )

    assert out["status"] == "research_isolated_signature_aligned"
    assert out["incumbent_candidate_source"] == "disabled_by_metadata"
    assert out["mismatch_keys"] == []


def test_build_latest_optuna_batch_summary_distinguishes_missing_child_summary(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    pointer_path = runtime_root / "experiments" / "optuna_batch" / "optuna_batch_last.json"
    _write_json(
        pointer_path,
        {
            "status": "completed",
            "batch_id": "optuna_batch_orphaned_child",
            "trader_types": ["stable"],
            "completed_trader_count": 1,
            "failed_trader_count": 0,
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "summary_path": "/app/runtime_data/experiments/optuna/missing_child/summary.json",
                }
            ],
            "artifacts": {},
            "aggregate": {},
        },
    )

    from zui.services.optional_capabilities_data_service import _build_latest_optuna_batch_summary

    out = _build_latest_optuna_batch_summary(
        runtime_root,
        repo_root=repo_root,
    )

    rows = _json_rows(_json_object(out, "diagnostics"), "incumbent_alignment_rows")
    assert rows[0]["status"] == "missing_child_summary"
    assert rows[0]["child_summary_path"] == "/app/runtime_data/experiments/optuna/missing_child/summary.json"

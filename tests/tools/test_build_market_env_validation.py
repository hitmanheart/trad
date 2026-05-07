"""
文件路径：tests/tools/test_build_market_env_validation.py
文件名：test_build_market_env_validation.py
文件职责：验证 MarketEnv 验证脚本默认参数与服务默认口径保持一致，避免手工脚本与周治理结论分叉。
"""

from __future__ import annotations

import importlib
import sys


def test_build_market_env_validation_cli_uses_validation_config_defaults(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_validation_report(*, index_symbols, write, config, pointer_path=None):
        captured["index_symbols"] = index_symbols
        captured["write"] = write
        captured["config"] = config
        captured["pointer_path"] = pointer_path
        return {
            "status": "ok",
            "run_id": "demo",
            "summary": {},
            "multi_index_divergence": {},
            "recommendations": [],
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_market_env_validation_report", _fake_generate_market_env_validation_report)
    monkeypatch.setattr(
        sys,
        "argv",
        ["build_market_env_validation.py", "--pointer-path", "runtime_data/test/demo_pointer.json", "--no-write"],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    assert captured["pointer_path"] == "runtime_data/test/demo_pointer.json"
    config = captured["config"]
    assert config.low_confidence_threshold == module.ValidationConfig().low_confidence_threshold
    assert config.turn_tolerance_days == module.ValidationConfig().turn_tolerance_days


def test_build_market_env_validation_cli_writes_shadow_training_manifest_only(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_validation_report(*, index_symbols, write, config, pointer_path=None):
        captured["index_symbols"] = index_symbols
        captured["write"] = write
        captured["config"] = config
        captured["pointer_path"] = pointer_path
        return {
            "status": "ok",
            "run_id": "demo",
            "summary": {},
            "multi_index_divergence": {},
            "market_env_shadow_training_spec_review": {
                "review_version": "market_env_shadow_training_spec_review_v1",
            },
            "recommendations": [],
            "artifacts": {},
        }

    def _fake_write_market_env_shadow_training_manifest_artifact(payload, *, output_root=None):
        captured["shadow_manifest_payload_run_id"] = payload.get("run_id")
        captured["shadow_manifest_output_root"] = output_root
        return {
            "manifest_version": "market_env_shadow_training_manifest_v1",
            "candidate_versions": {"candidate_feature_profile": "market_env_axis_repair_profile_v1_readonly"},
            "training_executed": False,
            "model_artifact_written": False,
            "formal_latest_written": False,
            "formal_consumers": [],
            "artifacts": {
                "last": "runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json"
            },
            "must_not_read_as": ["model_training_run", "active_pointer_change"],
        }

    monkeypatch.setattr(module, "generate_market_env_validation_report", _fake_generate_market_env_validation_report)
    monkeypatch.setattr(
        module,
        "write_market_env_shadow_training_manifest_artifact",
        _fake_write_market_env_shadow_training_manifest_artifact,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_market_env_validation.py",
            "--no-write",
            "--write-market-env-shadow-training-manifest",
            "--market-env-shadow-training-output-root",
            "runtime_data/tmp",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    assert captured["shadow_manifest_payload_run_id"] == "demo"
    assert captured["shadow_manifest_output_root"] == "runtime_data/tmp"


def test_build_market_env_validation_cli_writes_rl_probability_candidate_export(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_validation_report(*, index_symbols, write, config, pointer_path=None):
        captured["index_symbols"] = index_symbols
        captured["write"] = write
        captured["config"] = config
        captured["pointer_path"] = pointer_path
        return {
            "status": "ok",
            "run_id": "demo",
            "summary": {},
            "multi_index_divergence": {},
            "recommendations": [],
            "artifacts": {},
        }

    def _fake_write_rl_observation_probability_candidate_export_artifact(payload, *, output_root=None):
        captured["rl_export_payload_run_id"] = payload.get("run_id")
        captured["rl_export_output_root"] = output_root
        return {
            "export_version": "rl_observation_probability_candidate_export_v1",
            "candidate_observation_schema_version": (
                "d1_observation_v10_marketprob5_axisfacts_candidate"
            ),
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
            "feature_count": 14,
            "coverage_read": {"exported_sample_row_count": 1},
            "write_policy": {"formal_latest_written": False},
            "formal_consumers": [],
            "artifacts": {
                "last": (
                    "runtime_data/tmp/rl_observation_probability_candidate/"
                    "rl_observation_probability_candidate_export_last.json"
                )
            },
            "must_not_read_as": ["training_dataset", "formal_rl_cutover"],
        }

    monkeypatch.setattr(module, "generate_market_env_validation_report", _fake_generate_market_env_validation_report)
    monkeypatch.setattr(
        module,
        "write_rl_observation_probability_candidate_export_artifact",
        _fake_write_rl_observation_probability_candidate_export_artifact,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_market_env_validation.py",
            "--no-write",
            "--write-rl-observation-probability-candidate-export",
            "--rl-observation-probability-candidate-output-root",
            "runtime_data/tmp",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    assert captured["rl_export_payload_run_id"] == "demo"
    assert captured["rl_export_output_root"] == "runtime_data/tmp"


def test_build_market_env_validation_short_includes_rl_ablation_design() -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    payload = {
        "status": "ok",
        "run_id": "demo",
        "summary": {},
        "multi_index_divergence": {},
        "recommendations": [],
        "artifacts": {},
        "rl_observation_probability_vs_legacy_offline_ablation_design_review": {
            "review_version": (
                "rl_observation_probability_vs_legacy_offline_ablation_design_review_v1"
            ),
            "status": "design_ready_validation_only",
            "baseline_contract": {"observation_schema_version": "d1_observation_v9_sector13"},
            "candidate_contract": {
                "observation_schema_version": "d1_observation_v10_marketprob5_axisfacts_candidate"
            },
            "ready_for_runtime_profile": False,
            "ready_for_training_run": False,
            "formal_consumers": [],
        },
        "rl_observation_probability_vs_legacy_offline_ablation_readout_review": {
            "review_version": (
                "rl_observation_probability_vs_legacy_offline_ablation_readout_review_v1"
            ),
            "status": "readout_ready_validation_only",
            "observation_proxy_metrics": {"coverage_rate": 0.98},
            "ready_for_runtime_profile": False,
            "ready_for_training_run": False,
            "formal_consumers": [],
        },
    }

    short_payload = module._short(payload)

    review = (
        short_payload.get("rl_observation_probability_vs_legacy_offline_ablation_design_review")
        or {}
    )
    assert review.get("status") == "design_ready_validation_only"
    assert review.get("ready_for_runtime_profile") is False
    assert review.get("ready_for_training_run") is False
    readout = (
        short_payload.get("rl_observation_probability_vs_legacy_offline_ablation_readout_review")
        or {}
    )
    assert readout.get("status") == "readout_ready_validation_only"
    assert (readout.get("observation_proxy_metrics") or {}).get("coverage_rate") == 0.98
    assert readout.get("ready_for_runtime_profile") is False
    assert readout.get("ready_for_training_run") is False


def test_build_market_env_validation_short_includes_boundary_exclusion_summary() -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    payload = {
        "status": "ok",
        "run_id": "demo",
        "summary": {},
        "multi_index_divergence": {},
        "recommendations": [],
        "artifacts": {},
        "market_env_four_axis_boundary_candidate_review": {
            "boundary_exclusion_or_split_review": {
                "business_decision_summary": {
                    "recommended_policy": "split_or_exclude_before_any_future_weighting",
                    "primary_do_not_repeat": "boundary_resampling_proxy",
                    "blocked_from_shadow_spec_reason": (
                        "missing_full_model_flat_ece_top2_turn_validation"
                    ),
                    "formal_consumers": [],
                    "ready_for_shadow_spec": False,
                    "ready_for_training_run": False,
                },
                "full_model_no_write_comparison_read": {
                    "status": "blocked_until_candidate_no_write_metrics_exist",
                    "current_formal_metric_read": {
                        "probability_flat_distribution_rate_mean": 0.75,
                        "confidence_ece_proxy_mean": 0.06,
                        "probability_top2_margin_mean": 0.068,
                        "turn_capture_rate_mean": 1.0,
                    },
                    "candidate_metric_read": {},
                    "formal_consumers": [],
                    "ready_for_training_run": False,
                },
            }
        },
    }

    short_payload = module._short(payload)

    summary = short_payload.get("market_env_boundary_exclusion_or_split_summary") or {}
    assert summary.get("recommended_policy") == "split_or_exclude_before_any_future_weighting"
    assert summary.get("primary_do_not_repeat") == "boundary_resampling_proxy"
    assert (
        summary.get("blocked_from_shadow_spec_reason")
        == "missing_full_model_flat_ece_top2_turn_validation"
    )
    assert summary.get("formal_consumers") == []
    assert summary.get("ready_for_shadow_spec") is False
    assert summary.get("ready_for_training_run") is False
    compare = (
        short_payload.get("market_env_boundary_full_model_no_write_comparison_read") or {}
    )
    assert compare.get("status") == "blocked_until_candidate_no_write_metrics_exist"
    current = compare.get("current_formal_metric_read") or {}
    assert current.get("probability_flat_distribution_rate_mean") == 0.75
    assert compare.get("candidate_metric_read") == {}
    assert compare.get("ready_for_training_run") is False

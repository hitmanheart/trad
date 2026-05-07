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


def test_build_market_env_validation_cli_writes_boundary_candidate_pointer(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_validation_report(*, index_symbols, write, config, pointer_path=None):
        captured["write"] = write
        captured["pointer_path"] = pointer_path
        captured["config"] = config
        return {
            "status": "ok",
            "run_id": "demo",
            "summary": {},
            "multi_index_divergence": {},
            "recommendations": [],
            "artifacts": {},
        }

    def _fake_write_market_env_boundary_candidate_pointer_artifact(
        *,
        candidate_id,
        source_pointer_path=None,
        output_root=None,
        config=None,
    ):
        captured["candidate_id"] = candidate_id
        captured["source_pointer_path"] = source_pointer_path
        captured["boundary_output_root"] = output_root
        captured["boundary_config"] = config
        return {
            "pointer_version": "market_env_boundary_candidate_pointer_v1",
            "candidate_id": candidate_id,
            "status": "ready",
            "source_pointer_path": source_pointer_path,
            "validation_only": True,
            "proxy_transform_validation_only": True,
            "formal_latest_written": False,
            "formal_consumers": [],
            "candidate_transform_summary": {"rows_removed": 1, "rows_transformed": 0},
            "artifacts": {
                "pointer": (
                    "runtime_data/tmp/market_env_boundary_candidate/"
                    "exclude_medium_low_confidence_boundary_from_resampling/"
                    "demo/market_env_boundary_candidate_pointer_last.json"
                )
            },
            "must_not_read_as": ["formal_latest_history_manifest_written"],
        }

    monkeypatch.setattr(module, "generate_market_env_validation_report", _fake_generate_market_env_validation_report)
    monkeypatch.setattr(
        module,
        "write_market_env_boundary_candidate_pointer_artifact",
        _fake_write_market_env_boundary_candidate_pointer_artifact,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_market_env_validation.py",
            "--no-write",
            "--pointer-path",
            "runtime_data/test/source_pointer.json",
            "--write-market-env-boundary-candidate-pointer",
            "exclude_medium_low_confidence_boundary_from_resampling",
            "--market-env-boundary-candidate-output-root",
            "runtime_data/tmp",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    assert captured["pointer_path"] == "runtime_data/test/source_pointer.json"
    assert captured["candidate_id"] == "exclude_medium_low_confidence_boundary_from_resampling"
    assert captured["source_pointer_path"] == "runtime_data/test/source_pointer.json"
    assert captured["boundary_output_root"] == "runtime_data/tmp"
    assert captured["boundary_config"] is captured["config"]


def test_build_market_env_validation_cli_writes_trend_override_candidate_pointer(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_validation_report(*, index_symbols, write, config, pointer_path=None):
        captured["write"] = write
        captured["pointer_path"] = pointer_path
        return {
            "status": "ok",
            "run_id": "demo",
            "summary": {},
            "multi_index_divergence": {},
            "recommendations": [],
            "artifacts": {},
        }

    def _fake_write_market_env_trend_override_candidate_pointer_artifact(
        *,
        candidate_id,
        source_pointer_path=None,
        output_root=None,
    ):
        captured["trend_candidate_id"] = candidate_id
        captured["trend_source_pointer_path"] = source_pointer_path
        captured["trend_output_root"] = output_root
        return {
            "pointer_version": "market_env_trend_override_candidate_pointer_v1",
            "candidate_id": candidate_id,
            "status": "ready",
            "source_pointer_path": source_pointer_path,
            "validation_only": True,
            "proxy_transform_validation_only": True,
            "formal_latest_written": False,
            "formal_history_written": False,
            "active_pointer_updated": False,
            "formal_consumers": [],
            "candidate_transform_summary": {
                "trend_direction_rows_changed": 2,
                "probability_distribution_recomputed": False,
            },
            "artifacts": {
                "pointer": (
                    "runtime_data/tmp/market_env_trend_override_candidate/"
                    "score_ema3_ema5_raw_v1/demo/market_env_trend_override_candidate_pointer_last.json"
                )
            },
            "must_not_read_as": ["formal_analyze_trend_replacement"],
        }

    monkeypatch.setattr(module, "generate_market_env_validation_report", _fake_generate_market_env_validation_report)
    monkeypatch.setattr(
        module,
        "write_market_env_trend_override_candidate_pointer_artifact",
        _fake_write_market_env_trend_override_candidate_pointer_artifact,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_market_env_validation.py",
            "--no-write",
            "--pointer-path",
            "runtime_data/test/source_pointer.json",
            "--write-market-env-trend-override-candidate-pointer",
            "score_ema3_ema5_raw_v1",
            "--market-env-trend-override-candidate-output-root",
            "runtime_data/tmp",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    assert captured["pointer_path"] == "runtime_data/test/source_pointer.json"
    assert captured["trend_candidate_id"] == "score_ema3_ema5_raw_v1"
    assert captured["trend_source_pointer_path"] == "runtime_data/test/source_pointer.json"
    assert captured["trend_output_root"] == "runtime_data/tmp"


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

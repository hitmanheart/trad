"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_isolated_training_spec_review_service.py
文件名：test_distribution_r_track_isolated_training_spec_review_service.py
文件职责：验证 `P2-R1` isolated training spec review 只读承接物会定义实验规格与阻断边界，但不会启动训练或改正式 RL 主链。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.preflight.distribution_r_track_isolated_training_runtime_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_ISOLATED_OUTPUT_ROOT,
    generate_distribution_r_track_isolated_training_runtime,
)
from zservices.preflight.distribution_r_track_isolated_training_spec_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_isolated_training_spec_review,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def test_generate_distribution_r_track_isolated_training_spec_review_builds_spec_only_payload(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_isolated_ablation_pre_review_v1",
            "review_summary": {
                "review_status": "ready_for_isolated_ablation_design",
                "ready_for_isolated_ablation_design": True,
            },
            "ready_for_training_run": False,
        },
    )
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_no_write_ablation_readout_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_no_write_ablation_readout_v1",
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "recommended_feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                ],
                "deferred_feature_names": ["dragon_tiger_sell_pressure_score"],
                "source_fact_version": "distribution_risk_fact_v1",
            },
            "observation_proxy_metrics": {
                "candidate_ready_count": 115,
                "candidate_pack_coverage_mean": 0.99,
            },
            "verdict": {
                "status": "worth_isolated_training_experiment",
            },
            "ready_for_training_run": False,
            "ready_for_runtime_profile": False,
        },
    )

    out = generate_distribution_r_track_isolated_training_spec_review(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "isolated_training_spec_ready"
    assert out["baseline_contract"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    candidate_contract = out["candidate_contract"]
    assert candidate_contract["contract_name"] == "distribution_risk_low_dim_v1_candidate"
    assert candidate_contract["feature_count_delta"] == 3
    assert candidate_contract["candidate_observation_schema_version_draft"].endswith(
        "_distribution_risk_candidate_draft"
    )
    spec = out["isolated_training_spec"]
    assert spec["training_run_allowed_now"] is False
    assert spec["compare_scope"]["first_pass_traders"] == ["stable", "trend"]
    assert spec["training_budget_draft"]["stage1_timesteps"] == 1_000_000
    preflight = out["shadow_run_preflight_readiness"]
    assert preflight["status"] == "design_ready_pending_candidate_runtime"
    checks = {
        row["check_id"]: row["passed"]
        for row in preflight["checks"]
        if isinstance(row, dict) and isinstance(row.get("check_id"), str)
    }
    assert checks["no_write_verdict_supports_isolated_training"] is True
    assert checks["pre_review_ready_for_design"] is True
    assert checks["candidate_observation_runtime_implemented"] is False
    assert checks["isolated_writer_ready"] is False
    assert out["readiness"]["ready_for_isolated_training_spec"] is True
    assert out["readiness"]["ready_for_training_run"] is False
    assert out["ready_for_runtime_profile"] is False
    assert "formal_rl_cutover" in out["must_not_read_as"]
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json"
    ).exists()


def test_generate_distribution_r_track_isolated_training_spec_review_blocks_when_no_write_verdict_not_ready(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_isolated_ablation_pre_review_v1",
            "review_summary": {
                "review_status": "stay_coverage_only",
                "ready_for_isolated_ablation_design": False,
            },
            "ready_for_training_run": False,
        },
    )
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_no_write_ablation_readout_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_no_write_ablation_readout_v1",
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "recommended_feature_names": ["distribution_risk_score"],
            },
            "verdict": {
                "status": "stay_no_write_research_only",
            },
            "ready_for_training_run": False,
            "ready_for_runtime_profile": False,
        },
    )

    out = generate_distribution_r_track_isolated_training_spec_review(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=False,
    )

    assert out["status"] == "isolated_training_spec_blocked"
    assert out["readiness"]["ready_for_isolated_training_spec"] is False
    preflight = out["shadow_run_preflight_readiness"]
    assert preflight["status"] == "blocked_before_isolated_training_spec"
    assert "no_write_verdict_not_ready_for_isolated_training" in preflight["blocking_reasons"]
    assert "recommended_feature_pack_below_minimum" in preflight["blocking_reasons"]
    assert out["ready_for_training_run"] is False
    assert out["ready_for_runtime_profile"] is False


def test_generate_distribution_r_track_isolated_training_spec_review_reads_runtime_and_writer_when_ready(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_isolated_ablation_pre_review_v1",
            "review_summary": {
                "review_status": "ready_for_isolated_ablation_design",
                "ready_for_isolated_ablation_design": True,
            },
            "ready_for_training_run": False,
        },
    )
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_no_write_ablation_readout_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_no_write_ablation_readout_v1",
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "recommended_feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                ],
                "deferred_feature_names": ["dragon_tiger_sell_pressure_score"],
                "source_fact_version": "distribution_risk_fact_v1",
            },
            "observation_proxy_metrics": {
                "candidate_ready_count": 115,
                "candidate_pack_coverage_mean": 0.99,
            },
            "verdict": {
                "status": "worth_isolated_training_experiment",
            },
            "ready_for_training_run": False,
            "ready_for_runtime_profile": False,
        },
    )

    initial = generate_distribution_r_track_isolated_training_spec_review(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=True,
    )
    assert (
        initial["shadow_run_preflight_readiness"]["status"]
        == "design_ready_pending_candidate_runtime"
    )

    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_observation_candidate_last.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "summary": {
                "row_count_total": 4,
                "high_or_critical_row_count": 2,
                "feature_non_null_count": {
                    "distribution_risk_score": 4,
                    "confidence_score": 4,
                    "rolling_3d_distribution_risk_score_mean": 4,
                },
            },
            "feature_contract": {
                "feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                    "dragon_tiger_sell_pressure_score",
                ]
            },
            "by_trader": {
                "stable": {"row_count": 1, "feature_rows": [{"symbol": "AAA"}]},
                "trend": {"row_count": 1, "feature_rows": [{"symbol": "BBB"}]},
                "opportunistic": {"row_count": 1, "feature_rows": [{"symbol": "CCC"}]},
                "explorer": {"row_count": 1, "feature_rows": [{"symbol": "DDD"}]},
            },
        },
    )
    generate_distribution_r_track_isolated_training_runtime(
        runtime_root=runtime_root,
        output_root=runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data"),
        as_of_date=as_of,
        write=True,
    )

    out = generate_distribution_r_track_isolated_training_spec_review(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=False,
    )

    preflight = out["shadow_run_preflight_readiness"]
    checks = {
        row["check_id"]: row["passed"]
        for row in preflight["checks"]
        if isinstance(row, dict) and isinstance(row.get("check_id"), str)
    }
    assert preflight["status"] == "manual_isolated_run_approval_prereqs_ready"
    assert preflight["design_prereqs_ready"] is True
    assert preflight["design_ready_for_manual_isolated_run_approval"] is True
    assert checks["candidate_observation_runtime_implemented"] is True
    assert checks["isolated_writer_ready"] is True
    candidate_impl = preflight["candidate_implementation_readiness"]
    assert candidate_impl["candidate_implementation_ready"] is True
    assert candidate_impl["blocking_reason"] == "manual_isolated_run_not_started"
    assert "candidate_observation_builder_runtime" in candidate_impl["implemented_change_surfaces"]
    assert "isolated_candidate_manifest_writer" in candidate_impl["implemented_change_surfaces"]
    assert out["readiness"]["ready_for_training_run"] is False
    assert out["recommended_next_step"].startswith("runtime / writer 已齐")
    assert out["runtime_artifacts"]["observation_runtime_last"].endswith(
        "distribution_r_track_observation_runtime_last.json"
    )
    assert out["runtime_artifacts"]["manifest_last"].endswith(
        "distribution_r_track_isolated_training_manifest_last.json"
    )
    command_draft = preflight["manual_isolated_run_command_draft"]
    assert command_draft["future_entrypoint_options"] == [
        "tools/run_distribution_r_track_isolated_training.py"
    ]
    assert f"--isolated-output-root {DEFAULT_ISOLATED_OUTPUT_ROOT.as_posix()}" in command_draft["required_future_flags"]

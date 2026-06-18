"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_isolated_training_runtime_service.py
文件名：test_distribution_r_track_isolated_training_runtime_service.py
文件职责：验证 `P2-R1` research-only isolated runtime / manifest 骨架只写 tmp 产物，并能向 spec review 提供 candidate runtime/writer readiness。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.preflight.distribution_r_track_isolated_training_runtime_service import (
    DEFAULT_OUTPUT_ROOT,
    MANIFEST_SCHEMA_VERSION,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_isolated_training_runtime,
    read_distribution_r_track_isolated_runtime_readiness,
)
from zservices.preflight.distribution_r_track_isolated_training_spec_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _isolated_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_OUTPUT_ROOT.relative_to("runtime_data")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def test_generate_distribution_r_track_isolated_training_runtime_writes_candidate_runtime_and_manifest(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "as_of_date": as_of,
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "candidate_observation_schema_version_draft": (
                    "d1_observation_v10_distribution_risk_candidate_draft"
                ),
                "candidate_feature_set_id_draft": "distribution_risk_low_dim_v1_candidate",
                "added_feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                ],
            },
            "isolated_training_spec": {
                "compare_scope": {
                    "first_pass_traders": ["stable", "trend"],
                    "expand_only_if_first_pass_not_clearly_negative": [
                        "opportunistic",
                        "explorer",
                    ],
                }
            },
            "readiness": {
                "ready_for_isolated_training_spec": True,
            },
            "input_sources": {
                "distribution_r_track_no_write_ablation_readout": (
                    "runtime_data/research/distribution_r_track/"
                    "distribution_r_track_no_write_ablation_readout_last.json"
                )
            },
        },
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

    out = generate_distribution_r_track_isolated_training_runtime(
        runtime_root=runtime_root,
        output_root=_isolated_root_under(runtime_root),
        as_of_date=as_of,
        write=True,
    )

    runtime_payload = out["observation_runtime"]
    manifest_payload = out["manifest"]
    assert out["status"] == "candidate_runtime_ready"
    assert runtime_payload["schema_version"] == SCHEMA_VERSION
    assert runtime_payload["producer_version"] == PRODUCER_VERSION
    assert runtime_payload["baseline_observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert runtime_payload["candidate_feature_set_id_draft"] == "distribution_risk_low_dim_v1_candidate"
    assert runtime_payload["validation_scope"]["first_pass_traders"] == ["stable", "trend"]
    assert runtime_payload["summary"]["row_count_total"] == 4
    impl = runtime_payload["candidate_implementation_readiness"]
    assert impl["candidate_implementation_ready"] is True
    assert impl["blocking_reason"] == "manual_isolated_run_not_started"
    assert "candidate_observation_builder_runtime" in impl["implemented_change_surfaces"]
    assert "isolated_candidate_manifest_writer" in impl["implemented_change_surfaces"]
    assert runtime_payload["ready_for_runtime_profile"] is False
    assert runtime_payload["ready_for_training_run"] is False

    assert manifest_payload["schema_version"] == MANIFEST_SCHEMA_VERSION
    assert manifest_payload["status"] == "candidate_manifest_ready"
    assert manifest_payload["source_observation_candidate_path"].endswith(
        "distribution_r_track_observation_candidate_last.json"
    )
    assert manifest_payload["rollback_observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert manifest_payload["validation_scope_traders"] == [
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    ]
    assert manifest_payload["metadata"]["candidate_implementation_readiness"][
        "candidate_implementation_ready"
    ] is True

    readiness = read_distribution_r_track_isolated_runtime_readiness(
        output_root=_isolated_root_under(runtime_root),
        as_of_date=as_of,
    )
    assert readiness["candidate_runtime_ready"] is True
    assert readiness["isolated_writer_ready"] is True
    assert readiness["candidate_implementation_ready"] is True
    assert readiness["blocking_reason"] == "manual_isolated_run_not_started"
    assert readiness["paths"]["observation_runtime_last"].endswith(
        "distribution_r_track_observation_runtime_last.json"
    )
    assert readiness["paths"]["manifest_last"].endswith(
        "distribution_r_track_isolated_training_manifest_last.json"
    )

    assert (
        _isolated_root_under(runtime_root) / "distribution_r_track_observation_runtime_last.json"
    ).exists()
    assert (
        _isolated_root_under(runtime_root) / "distribution_r_track_isolated_training_manifest_last.json"
    ).exists()


def test_generate_distribution_r_track_isolated_training_runtime_blocks_when_first_pass_scope_missing(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "as_of_date": as_of,
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "added_feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                ],
            },
            "isolated_training_spec": {
                "compare_scope": {
                    "first_pass_traders": ["stable", "trend"],
                    "expand_only_if_first_pass_not_clearly_negative": ["opportunistic"],
                }
            },
            "readiness": {
                "ready_for_isolated_training_spec": True,
            },
        },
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
                "row_count_total": 1,
                "feature_non_null_count": {
                    "distribution_risk_score": 1,
                    "confidence_score": 1,
                    "rolling_3d_distribution_risk_score_mean": 1,
                },
            },
            "feature_contract": {
                "feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                ]
            },
            "by_trader": {
                "trend": {"row_count": 1, "feature_rows": [{"symbol": "BBB"}]},
            },
        },
    )

    out = generate_distribution_r_track_isolated_training_runtime(
        runtime_root=runtime_root,
        output_root=_isolated_root_under(runtime_root),
        as_of_date=as_of,
        write=False,
    )

    runtime_payload = out["observation_runtime"]
    manifest_payload = out["manifest"]
    assert out["status"] == "blocked_missing_first_pass_scope_rows"
    assert runtime_payload["candidate_implementation_readiness"]["candidate_implementation_ready"] is False
    assert runtime_payload["validation_scope"]["missing_scope_traders"] == ["stable", "opportunistic"]
    assert manifest_payload["status"] == "blocked_before_candidate_runtime_ready"

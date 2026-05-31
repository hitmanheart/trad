"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_no_write_ablation_readout_service.py
文件名：test_distribution_r_track_no_write_ablation_readout_service.py
文件职责：验证 R轨 no-write ablation 代理读板只读复用推荐特征包，且不改正式 RL 边界。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_no_write_ablation_readout_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_no_write_ablation_readout,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_distribution_r_track_no_write_ablation_readout_marks_worth_isolated_experiment(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_observation_candidate_last.json",
        {
            "as_of_date": as_of,
            "summary": {"row_count_total": 120, "high_or_critical_row_count": 14},
            "by_trader": {
                "stable": {
                    "feature_rows": [
                        {
                            "symbol": "AAA.SZ",
                            "risk_level": "high",
                            "observation_candidate_features": {
                                "distribution_risk_score": 88.0,
                                "confidence_score": 0.91,
                                "rolling_3d_distribution_risk_score_mean": 80.0,
                                "rolling_3d_distribution_risk_score_max": 88.0,
                                "rolling_3d_confidence_score_mean": 0.82,
                                "rolling_3d_high_or_critical_days": 2,
                            },
                        }
                    ]
                }
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "summary": {
                "replayed_window_count": 120,
                "candidate_ready_count": 115,
                "row_count_total": 42096,
                "high_or_critical_row_count": 295,
                "feature_non_null_rate": {
                    "distribution_risk_score": 1.0,
                    "confidence_score": 1.0,
                    "rolling_3d_distribution_risk_score_mean": 1.0,
                    "rolling_3d_distribution_risk_score_max": 1.0,
                    "rolling_3d_confidence_score_mean": 1.0,
                    "rolling_3d_high_or_critical_days": 1.0,
                },
            },
        },
    )
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json",
        {
            "as_of_date": as_of,
            "review_summary": {
                "review_status": "ready_for_isolated_ablation_design",
                "ready_for_isolated_ablation_design": True,
            },
            "recommended_feature_pack": {
                "feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "rolling_3d_distribution_risk_score_mean",
                    "rolling_3d_distribution_risk_score_max",
                    "rolling_3d_confidence_score_mean",
                    "rolling_3d_high_or_critical_days",
                ],
                "deferred_features": ["dragon_tiger_sell_pressure_score", "market_confirmation_score"],
                "source_fact_version": "distribution_risk_fact_v1",
            },
        },
    )

    out = generate_distribution_r_track_no_write_ablation_readout(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_r_track",
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["baseline_contract"]["distribution_risk_feature_count"] == 0
    assert out["candidate_contract"]["recommended_feature_names"] == [
        "distribution_risk_score",
        "confidence_score",
        "rolling_3d_distribution_risk_score_mean",
        "rolling_3d_distribution_risk_score_max",
        "rolling_3d_confidence_score_mean",
        "rolling_3d_high_or_critical_days",
    ]
    assert out["verdict"]["status"] == "worth_isolated_training_experiment"
    assert out["verdict"]["readout_is_formal_ablation_result"] is False
    assert out["ready_for_training_run"] is False
    assert out["ready_for_runtime_profile"] is False
    assert out["safety_floor"]["training_started"] is False
    assert "formal_rl_cutover" in out["must_not_read_as"]
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_no_write_ablation_readout_last.json"
    ).exists()


def test_generate_distribution_r_track_no_write_ablation_readout_stays_research_only_when_pre_review_blocks(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_observation_candidate_last.json",
        {"as_of_date": as_of, "summary": {"row_count_total": 4}},
    )
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "summary": {
                "candidate_ready_count": 2,
                "feature_non_null_rate": {"distribution_risk_score": 0.5, "confidence_score": 0.5},
            },
        },
    )
    _write_json(
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json",
        {
            "as_of_date": as_of,
            "review_summary": {"ready_for_isolated_ablation_design": False},
            "recommended_feature_pack": {"feature_names": ["distribution_risk_score"]},
        },
    )

    out = generate_distribution_r_track_no_write_ablation_readout(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_r_track",
        as_of_date=as_of,
        write=False,
    )

    assert out["verdict"]["status"] == "stay_no_write_research_only"
    assert "r_track_pre_review_not_ready" in out["verdict"]["blocking_reasons"]
    assert "distribution_risk_score_coverage_below_threshold" in out["verdict"]["blocking_reasons"]
    assert out["ready_for_training_run"] is False
    assert out["ready_for_runtime_profile"] is False

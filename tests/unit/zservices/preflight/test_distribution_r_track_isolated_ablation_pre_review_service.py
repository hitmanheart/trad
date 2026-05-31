"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_isolated_ablation_pre_review_service.py
文件名：test_distribution_r_track_isolated_ablation_pre_review_service.py
文件职责：验证 `P2-R1` isolated ablation pre-review 的只读聚合逻辑、推荐特征包与边界约束。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_isolated_ablation_pre_review_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_isolated_ablation_pre_review,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_distribution_r_track_isolated_ablation_pre_review_marks_ready_and_recommends_stable_pack(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_observation_candidate_last.json",
        {
            "as_of_date": as_of,
            "schema_version": "distribution_r_track_observation_candidate_v1",
            "feature_contract": {
                "feature_names": [
                    "distribution_risk_score",
                    "confidence_score",
                    "dragon_tiger_sell_pressure_score",
                    "market_confirmation_score",
                    "rolling_3d_distribution_risk_score_mean",
                    "rolling_3d_distribution_risk_score_max",
                    "rolling_3d_confidence_score_mean",
                    "rolling_3d_high_or_critical_days",
                ],
                "source_fact_version": "distribution_risk_fact_v1",
            },
            "summary": {"row_count_total": 100},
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
                "rolling_window_sample_count_mean": 2.65,
                "rolling_window_sample_count_max": 3,
                "feature_non_null_rate": {
                    "distribution_risk_score": 1.0,
                    "confidence_score": 1.0,
                    "dragon_tiger_sell_pressure_score": 0.0,
                    "market_confirmation_score": 0.0,
                    "rolling_3d_distribution_risk_score_mean": 1.0,
                    "rolling_3d_distribution_risk_score_max": 1.0,
                    "rolling_3d_confidence_score_mean": 1.0,
                    "rolling_3d_high_or_critical_days": 1.0,
                },
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "as_of_date": as_of,
            "track_reviews": {
                "r_track": {
                    "promotion_view": "candidate_ready_for_isolated_ablation_with_long_window_support",
                    "summary_line": "R轨已具备长窗 research-only 覆盖率证据，可进入隔离 ablation。",
                }
            },
        },
    )

    out = generate_distribution_r_track_isolated_ablation_pre_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_r_track",
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["review_summary"]["review_status"] == "ready_for_isolated_ablation_design"
    assert out["review_summary"]["ready_for_isolated_ablation_design"] is True
    assert out["recommended_feature_pack"]["feature_names"] == [
        "distribution_risk_score",
        "confidence_score",
        "rolling_3d_distribution_risk_score_mean",
        "rolling_3d_distribution_risk_score_max",
        "rolling_3d_confidence_score_mean",
        "rolling_3d_high_or_critical_days",
    ]
    assert "dragon_tiger_sell_pressure_score" in out["recommended_feature_pack"]["deferred_features"]
    assert "market_confirmation_score" in out["recommended_feature_pack"]["deferred_features"]
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json"
    ).exists()


def test_generate_distribution_r_track_isolated_ablation_pre_review_stays_coverage_only_when_thresholds_not_met(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_observation_candidate_last.json",
        {
            "as_of_date": as_of,
            "feature_contract": {"feature_names": ["distribution_risk_score"], "source_fact_version": "v1"},
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "summary": {
                "replayed_window_count": 20,
                "candidate_ready_count": 2,
                "row_count_total": 10,
                "feature_non_null_rate": {"distribution_risk_score": 0.5},
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "as_of_date": as_of,
            "track_reviews": {"r_track": {"promotion_view": "insufficient_evidence", "summary_line": "样本不足。"}},
        },
    )

    out = generate_distribution_r_track_isolated_ablation_pre_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_r_track",
        as_of_date=as_of,
        write=False,
    )

    assert out["review_summary"]["review_status"] == "stay_coverage_only"
    assert out["review_summary"]["ready_for_isolated_ablation_design"] is False
    assert "r_track_phase5_not_long_window_ready" in (out["review_summary"]["blocking_reasons"] or [])
    assert "r_track_replayed_window_count_below_threshold" in (out["review_summary"]["blocking_reasons"] or [])
    assert "r_track_no_recommended_feature_pack" in (out["review_summary"]["blocking_reasons"] or [])

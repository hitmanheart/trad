"""
文件路径：tests/unit/zservices/preflight/test_distribution_phase5_gate_review_service.py
文件名：test_distribution_phase5_gate_review_service.py
文件职责：验证 `P5-M1` 分轨门槛评估摘要的最小汇总逻辑、只读边界与 history 写入。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_phase5_gate_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    build_distribution_phase5_gate_review_summary,
    generate_distribution_phase5_gate_review,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def _track_root_under(runtime_root: Path, track: str) -> Path:
    return runtime_root / "research" / f"distribution_{track}_track"


def test_generate_distribution_phase5_gate_review_summarizes_current_track_signals(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "distribution_plan_adjustment_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "research_only": True,
            "summary": {"adjusted_count": 2, "blocked_count": 1},
        },
    )
    _write_json(
        _track_root_under(runtime_root, "s") / "distribution_s_track_selector_compare_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "baseline_candidate_count": 4,
                "dropped_high_risk_count": 2,
                "delta_future_return_5d_mean": 0.03,
            },
        },
    )
    _write_json(
        _track_root_under(runtime_root, "r") / "distribution_r_track_observation_candidate_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "row_count_total": 5,
                "feature_non_null_count": {"distribution_risk_score": 5},
            },
            "ready_for_training_run": False,
        },
    )
    _write_json(
        _track_root_under(runtime_root, "d") / "distribution_d_track_exit_compare_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "held_exit_candidate_count": 1,
                "held_reduce_candidate_count": 0,
                "delta_future_return_5d_mean": -0.02,
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["formal_use_allowed"] is False
    assert "s_track" in out["summary"]["positive_tracks"]
    assert "r_track" in out["summary"]["positive_tracks"]
    assert "d_track" in out["summary"]["positive_tracks"]
    assert out["summary"]["blocker_tracks"] == []
    assert set(out["summary"]["caution_tracks"]) == {"t_track", "s_track", "r_track", "d_track"}
    assert out["summary"]["ready_for_manual_review_tracks"] == []
    assert out["summary"]["decision_hint"] == "still_research_only_wait_more_evidence"
    assert out["track_reviews"]["t_track"]["promotion_view"] == "needs_long_window_replay"
    assert out["track_reviews"]["s_track"]["promotion_view"] == "positive_research_signal_but_sample_thin"
    assert out["track_reviews"]["r_track"]["promotion_view"] == "candidate_ready_for_isolated_ablation"
    assert out["track_reviews"]["d_track"]["promotion_view"] == "positive_research_signal_but_sample_thin"
    assert (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").exists()
    assert any((runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_history").glob("*.json"))


def test_generate_distribution_phase5_gate_review_marks_missing_tracks_as_insufficient(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date="2026-05-30",
        write=False,
    )

    assert out["status"] == "ready"
    assert set(out["summary"]["insufficient_tracks"]) == {"t_track", "s_track", "r_track", "d_track"}
    assert set(out["summary"]["blocker_tracks"]) == {"t_track", "s_track", "r_track", "d_track"}
    assert out["summary"]["caution_tracks"] == []
    assert out["summary"]["ready_for_manual_review_tracks"] == []
    assert out["summary"]["decision_hint"] == "still_research_only_blockers_present"
    assert out["track_reviews"]["s_track"]["promotion_view"] == "insufficient_evidence"
    assert out["track_reviews"]["r_track"]["promotion_view"] == "insufficient_evidence"
    assert out["track_reviews"]["d_track"]["promotion_view"] == "insufficient_evidence"


def test_build_distribution_phase5_gate_review_summary_extracts_manual_review_tracks() -> None:
    payload = {
        "status": "ready",
        "as_of_date": "2026-05-30",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "summary": {
            "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
            "decision_hint": "ready_for_track_specific_manual_review_only",
            "positive_tracks": ["t_track", "r_track"],
            "insufficient_tracks": ["d_track"],
            "blocker_tracks": [],
            "caution_tracks": ["s_track"],
            "ready_for_manual_review_tracks": ["t_track", "r_track"],
            "formal_promotion_allowed": False,
        },
        "track_reviews": {
            "t_track": {"promotion_view": "long_window_positive_but_still_research_only", "summary_line": "T轨长窗转正。"},
            "r_track": {
                "promotion_view": "isolated_no_write_ablation_positive_readout",
                "summary_line": "R轨可讨论进入下一步隔离设计。",
            },
        },
    }

    out = build_distribution_phase5_gate_review_summary(payload)

    assert out["status"] == "ready"
    assert out["decision_hint"] == "ready_for_track_specific_manual_review_only"
    assert out["ready_for_manual_review_tracks"] == ["t_track", "r_track"]
    assert out["track_review_summaries"][0]["track_id"] == "t_track"
    assert out["track_review_summaries"][0]["promotion_view"] == "long_window_positive_but_still_research_only"
    assert out["track_review_summaries"][2]["track_id"] == "r_track"


def test_generate_distribution_phase5_gate_review_prefers_t_track_long_window_payload(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "distribution_plan_adjustment_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "research_only": True,
            "summary": {"adjusted_count": 1, "blocked_count": 1},
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_t_track" / "distribution_t_track_long_window_eval_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 8,
                "evaluated_window_count": 2,
                "actionable_window_count": 2,
                "delta_plan_return_5d_proxy_mean": 0.05,
                "negative_return_improved_rate": 1.0,
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    assert out["track_reviews"]["t_track"]["promotion_view"] == "positive_research_signal_but_sample_thin"
    assert out["track_reviews"]["t_track"]["key_metrics"]["replayed_window_count"] == 8


def test_generate_distribution_phase5_gate_review_marks_t_track_long_window_positive_as_positive_track(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "distribution_plan_adjustment_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "research_only": True,
            "summary": {"adjusted_count": 2, "blocked_count": 0},
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_t_track" / "distribution_t_track_long_window_eval_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 120,
                "evaluated_window_count": 15,
                "actionable_window_count": 15,
                "delta_plan_return_5d_proxy_mean": 0.01,
                "negative_return_improved_rate": 0.8,
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    assert out["track_reviews"]["t_track"]["promotion_view"] == "long_window_positive_but_still_research_only"
    assert "t_track" in out["summary"]["positive_tracks"]
    assert "t_track" in out["summary"]["ready_for_manual_review_tracks"]


def test_generate_distribution_phase5_gate_review_prefers_s_track_backfill_payload(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_s_track" / "distribution_s_track_selector_compare_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "baseline_candidate_count": 4,
                "dropped_high_risk_count": 2,
                "delta_future_return_5d_mean": -0.01,
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_s_track" / "distribution_s_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 120,
                "actionable_window_count": 12,
                "improved_window_count": 9,
                "improved_window_rate": 0.75,
                "dropped_high_risk_count": 25,
                "delta_future_return_5d_mean": 0.02,
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    assert out["track_reviews"]["s_track"]["promotion_view"] == "positive_research_signal_with_long_window_support"
    assert out["track_reviews"]["s_track"]["key_metrics"]["replayed_window_count"] == 120


def test_generate_distribution_phase5_gate_review_prefers_s_track_soft_downweight_metrics(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_s_track" / "distribution_s_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 120,
                "actionable_window_count": 12,
                "improved_window_count": 2,
                "improved_window_rate": 0.1667,
                "dropped_high_risk_count": 25,
                "delta_future_return_5d_mean": -0.02,
                "risk_downweighted_symbol_count": 40,
                "downweighted_actionable_window_count": 18,
                "downweighted_improved_window_count": 13,
                "downweighted_improved_window_rate": 0.7222,
                "delta_downweighted_vs_baseline_future_return_5d_mean": 0.015,
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    s_review = out["track_reviews"]["s_track"]
    assert s_review["promotion_view"] == "positive_research_signal_with_long_window_support"
    assert s_review["key_metrics"]["evidence_mode"] == "soft_downweight"
    assert s_review["key_metrics"]["effective_delta_future_return_5d_mean"] == 0.015
    assert s_review["key_metrics"]["effective_actionable_window_count"] == 18
    assert "s_track" in out["summary"]["positive_tracks"]


def test_generate_distribution_phase5_gate_review_prefers_d_track_backfill_payload(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_d_track" / "distribution_d_track_exit_compare_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "held_exit_candidate_count": 1,
                "held_reduce_candidate_count": 0,
                "delta_future_return_5d_mean": 0.01,
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_d_track" / "distribution_d_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 120,
                "actionable_window_count": 12,
                "improved_window_count": 9,
                "improved_window_rate": 0.75,
                "held_exit_candidate_count": 18,
                "held_reduce_candidate_count": 6,
                "delta_future_return_5d_mean": -0.02,
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    assert out["track_reviews"]["d_track"]["promotion_view"] == "positive_research_signal_with_long_window_support"
    assert out["track_reviews"]["d_track"]["key_metrics"]["replayed_window_count"] == 120


def test_generate_distribution_phase5_gate_review_prefers_r_track_backfill_payload(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        _track_root_under(runtime_root, "r") / "distribution_r_track_observation_candidate_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "row_count_total": 5,
                "feature_non_null_count": {"distribution_risk_score": 5},
            },
            "ready_for_training_run": False,
        },
    )
    _write_json(
        _track_root_under(runtime_root, "r") / "distribution_r_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 120,
                "candidate_ready_count": 12,
                "row_count_total": 240,
                "high_or_critical_row_count": 16,
                "feature_non_null_rate": {
                    "distribution_risk_score": 1.0,
                    "rolling_3d_distribution_risk_score_mean": 1.0,
                },
            },
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    assert out["track_reviews"]["r_track"]["promotion_view"] == "candidate_ready_for_isolated_ablation_with_long_window_support"
    assert out["track_reviews"]["r_track"]["key_metrics"]["replayed_window_count"] == 120
    assert "r_track" in out["summary"]["positive_tracks"]


def test_generate_distribution_phase5_gate_review_prefers_r_track_no_write_ablation_readout(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_observation_candidate_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "row_count_total": 5,
                "feature_non_null_count": {"distribution_risk_score": 5},
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_r_track" / "distribution_r_track_backfill_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "replayed_window_count": 120,
                "candidate_ready_count": 12,
                "row_count_total": 240,
                "feature_non_null_rate": {"distribution_risk_score": 1.0},
            },
        },
    )
    _write_json(
        _track_root_under(runtime_root, "r") / "distribution_r_track_no_write_ablation_readout_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "verdict": {"status": "worth_isolated_training_experiment"},
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "recommended_feature_names": ["distribution_risk_score", "confidence_score"],
            },
            "observation_proxy_metrics": {
                "recommended_feature_count": 6,
                "candidate_pack_coverage_mean": 1.0,
                "candidate_ready_count": 115,
            },
            "ready_for_training_run": False,
            "ready_for_runtime_profile": False,
        },
    )

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=False,
    )

    assert out["track_reviews"]["r_track"]["promotion_view"] == "isolated_no_write_ablation_positive_readout"
    assert out["track_reviews"]["r_track"]["key_metrics"]["verdict_status"] == "worth_isolated_training_experiment"
    assert out["track_reviews"]["r_track"]["key_metrics"]["ready_for_training_run"] is False
    assert out["track_reviews"]["r_track"]["candidate_contract"]["recommended_feature_names"] == [
        "distribution_risk_score",
        "confidence_score",
    ]
    assert "r_track" in out["summary"]["positive_tracks"]

"""
文件路径：tests/unit/zservices/preflight/test_distribution_phase5_gate_review_service.py
文件名：test_distribution_phase5_gate_review_service.py
文件职责：验证 `P5-M1` 分轨门槛评估摘要的最小汇总逻辑、只读边界与 history 写入。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.distribution_phase5_gate_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    build_distribution_phase5_gate_review_summary,
    generate_distribution_phase5_gate_review,
)


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_json_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _write_json(path: Path, payload: dict[str, object]) -> None:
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
    summary = _require_json_dict(out["summary"])
    track_reviews = _require_json_dict(out["track_reviews"])
    t_track = _require_json_dict(track_reviews["t_track"])
    positive_tracks = _require_json_list(summary["positive_tracks"])
    blocker_tracks = _require_json_list(summary["blocker_tracks"])
    caution_tracks = _require_json_list(summary["caution_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])
    retired_tracks = _require_json_list(summary["optional_retired_candidate_tracks"])

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["formal_use_allowed"] is False
    assert "s_track" not in positive_tracks
    assert "r_track" not in positive_tracks
    assert "d_track" not in positive_tracks
    assert blocker_tracks == []
    assert caution_tracks == ["t_track"]
    assert manual_review_tracks == []
    assert retired_tracks == ["s_track", "r_track", "d_track"]
    assert summary["decision_hint"] == "still_research_only_wait_more_evidence"
    assert t_track["promotion_view"] == "needs_long_window_replay"
    assert "s_track" not in track_reviews
    assert "r_track" not in track_reviews
    assert "d_track" not in track_reviews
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
    summary = _require_json_dict(out["summary"])
    insufficient_tracks = _require_json_list(summary["insufficient_tracks"])
    blocker_tracks = _require_json_list(summary["blocker_tracks"])
    caution_tracks = _require_json_list(summary["caution_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])
    retired_tracks = _require_json_list(summary["optional_retired_candidate_tracks"])
    track_reviews = _require_json_dict(out["track_reviews"])

    assert out["status"] == "ready"
    assert insufficient_tracks == ["t_track"]
    assert blocker_tracks == ["t_track"]
    assert caution_tracks == []
    assert manual_review_tracks == []
    assert retired_tracks == ["s_track", "r_track", "d_track"]
    assert summary["decision_hint"] == "still_research_only_blockers_present"
    assert "s_track" not in track_reviews
    assert "r_track" not in track_reviews
    assert "d_track" not in track_reviews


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
            "positive_tracks": ["t_track"],
            "insufficient_tracks": [],
            "blocker_tracks": [],
            "caution_tracks": [],
            "ready_for_manual_review_tracks": ["t_track"],
            "optional_retired_candidate_tracks": ["s_track", "r_track", "d_track"],
            "formal_promotion_allowed": False,
        },
        "track_reviews": {
            "t_track": {"promotion_view": "long_window_positive_but_still_research_only", "summary_line": "T轨长窗转正。"},
        },
    }

    out = build_distribution_phase5_gate_review_summary(payload)
    track_review_summaries = _require_json_list(out["track_review_summaries"])
    first_track_summary = _require_json_dict(track_review_summaries[0])

    assert out["status"] == "ready"
    assert out["decision_hint"] == "ready_for_track_specific_manual_review_only"
    assert out["ready_for_manual_review_tracks"] == ["t_track"]
    assert out["optional_retired_candidate_tracks"] == ["s_track", "r_track", "d_track"]
    assert first_track_summary["track_id"] == "t_track"
    assert first_track_summary["promotion_view"] == "long_window_positive_but_still_research_only"
    assert len(track_review_summaries) == 1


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
    track_reviews = _require_json_dict(out["track_reviews"])
    t_track = _require_json_dict(track_reviews["t_track"])
    key_metrics = _require_json_dict(t_track["key_metrics"])

    assert t_track["promotion_view"] == "positive_research_signal_but_sample_thin"
    assert key_metrics["replayed_window_count"] == 8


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
    track_reviews = _require_json_dict(out["track_reviews"])
    t_track = _require_json_dict(track_reviews["t_track"])
    summary = _require_json_dict(out["summary"])
    positive_tracks = _require_json_list(summary["positive_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])

    assert t_track["promotion_view"] == "long_window_positive_but_still_research_only"
    assert "t_track" in positive_tracks
    assert "t_track" in manual_review_tracks


def test_generate_distribution_phase5_gate_review_ignores_retired_s_track_payloads(tmp_path: Path) -> None:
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
    track_reviews = _require_json_dict(out["track_reviews"])
    summary = _require_json_dict(out["summary"])
    positive_tracks = _require_json_list(summary["positive_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])
    retired_tracks = _require_json_list(summary["optional_retired_candidate_tracks"])

    assert "s_track" not in track_reviews
    assert "s_track" not in positive_tracks
    assert "s_track" not in manual_review_tracks
    assert retired_tracks == ["s_track", "r_track", "d_track"]


def test_generate_distribution_phase5_gate_review_ignores_retired_d_track_payloads(tmp_path: Path) -> None:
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
    track_reviews = _require_json_dict(out["track_reviews"])
    summary = _require_json_dict(out["summary"])
    positive_tracks = _require_json_list(summary["positive_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])
    retired_tracks = _require_json_list(summary["optional_retired_candidate_tracks"])

    assert "d_track" not in track_reviews
    assert "d_track" not in positive_tracks
    assert "d_track" not in manual_review_tracks
    assert "d_track" in retired_tracks


def test_generate_distribution_phase5_gate_review_ignores_retired_r_track_backfill_payload(tmp_path: Path) -> None:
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
    track_reviews = _require_json_dict(out["track_reviews"])
    summary = _require_json_dict(out["summary"])
    positive_tracks = _require_json_list(summary["positive_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])
    retired_tracks = _require_json_list(summary["optional_retired_candidate_tracks"])

    assert "r_track" not in track_reviews
    assert "r_track" not in positive_tracks
    assert "r_track" not in manual_review_tracks
    assert "r_track" in retired_tracks


def test_generate_distribution_phase5_gate_review_ignores_retired_r_track_no_write_ablation_readout(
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
    track_reviews = _require_json_dict(out["track_reviews"])
    summary = _require_json_dict(out["summary"])
    positive_tracks = _require_json_list(summary["positive_tracks"])
    manual_review_tracks = _require_json_list(summary["ready_for_manual_review_tracks"])
    retired_tracks = _require_json_list(summary["optional_retired_candidate_tracks"])

    assert "r_track" not in track_reviews
    assert "r_track" not in positive_tracks
    assert "r_track" not in manual_review_tracks
    assert "r_track" in retired_tracks

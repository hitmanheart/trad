"""
文件路径：tests/unit/zservices/preflight/test_distribution_d_track_formal_pre_review_service.py
文件名：test_distribution_d_track_formal_pre_review_service.py
文件职责：验证 `P2-D1` 的 D轨 formal pre-review 只读聚合逻辑与边界。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_d_track_formal_pre_review_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_d_track_formal_pre_review,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_distribution_d_track_formal_pre_review_marks_ready_for_manual_review(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_d_track" / "distribution_d_track_exit_compare_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "watch_list_count": 4,
                "held_symbol_count": 2,
                "held_exit_candidate_count": 3,
                "held_reduce_candidate_count": 6,
                "delta_future_return_5d_mean": -0.03,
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
                "actionable_window_count": 59,
                "improved_window_count": 42,
                "held_exit_candidate_count": 18,
                "held_reduce_candidate_count": 125,
                "medium_held_reduce_hint_count": 111,
                "medium_held_observe_only_count": 13,
                "delta_future_return_5d_mean": -0.026,
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "as_of_date": as_of,
            "track_reviews": {
                "d_track": {
                    "promotion_view": "positive_research_signal_with_long_window_support",
                    "summary_line": "D轨已具备长窗 research-only 证据。",
                }
            },
        },
    )

    out = generate_distribution_d_track_formal_pre_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_d_track",
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["review_summary"]["review_status"] == "ready_for_manual_formal_explanation_review"
    assert out["review_summary"]["ready_for_manual_formal_review"] is True
    assert out["review_summary"]["manual_signoff_required"] is True
    assert out["review_summary"]["ready_for_formal_execution"] is False
    assert out["readiness_checks"]["phase5_d_track"]["long_window_ready"] is True
    assert out["readiness_checks"]["medium_hint_read"]["reduce_hint_dominant"] is True
    assert out["ready_for_formal_execution"] is False
    assert "formal_exit_gate" in out["must_not_read_as"]
    assert (
        runtime_root
        / "research"
        / "distribution_d_track"
        / "distribution_d_track_formal_pre_review_last.json"
    ).exists()


def test_generate_distribution_d_track_formal_pre_review_stays_research_only_when_evidence_is_thin(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"
    _write_json(
        runtime_root / "research" / "distribution_d_track" / "distribution_d_track_exit_compare_last.json",
        {
            "as_of_date": as_of,
            "status": "ready",
            "summary": {
                "held_exit_candidate_count": 0,
                "held_reduce_candidate_count": 1,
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
                "replayed_window_count": 8,
                "actionable_window_count": 2,
                "improved_window_count": 1,
                "held_exit_candidate_count": 0,
                "held_reduce_candidate_count": 1,
                "medium_held_reduce_hint_count": 0,
                "medium_held_observe_only_count": 1,
                "delta_future_return_5d_mean": 0.01,
            },
        },
    )
    _write_json(
        runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "as_of_date": as_of,
            "track_reviews": {
                "d_track": {
                    "promotion_view": "positive_research_signal_but_sample_thin",
                    "summary_line": "样本仍偏薄。",
                }
            },
        },
    )

    out = generate_distribution_d_track_formal_pre_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_d_track",
        as_of_date=as_of,
        write=False,
    )

    assert out["review_summary"]["review_status"] == "stay_research_only"
    assert out["review_summary"]["ready_for_manual_formal_review"] is False
    assert "d_track_phase5_not_long_window_ready" in out["review_summary"]["blocking_reasons"]
    assert "d_track_replayed_window_count_below_threshold" in out["review_summary"]["blocking_reasons"]
    assert "d_track_long_window_delta_not_negative" in out["review_summary"]["blocking_reasons"]
    assert out["ready_for_formal_execution"] is False

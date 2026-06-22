"""
文件路径：tests/unit/test_review_memory_service.py
文件名：test_review_memory_service.py
文件职责：验证长期记忆只读取 review_case_pack，并稳定产出活跃经验提醒。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight.review_memory_service import generate_review_memory_report


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_review_memory_report_aggregates_case_pack_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-01__real__1.json",
        {
            "case_meta": {"case_id": "2026-03-01__real", "as_of_date": "2026-03-01", "source_lane": "real"},
            "market_plan_summary": {"market_env": {"environment": "bear"}},
            "local_hypothesis_candidates": [
                {"code": "low_conviction_or_no_valid_order", "confidence": "medium", "evidence": ["orders empty"]},
                {"code": "trade_gate_blocked", "confidence": "high", "evidence": ["gate blocked"]},
            ],
        },
    )
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-02__paper__1.json",
        {
            "case_meta": {"case_id": "2026-03-02__paper", "as_of_date": "2026-03-02", "source_lane": "paper"},
            "market_plan_summary": {"market_env": {"environment": "bear"}},
            "local_hypothesis_candidates": [
                {"code": "low_conviction_or_no_valid_order", "confidence": "medium", "evidence": ["still empty"]},
            ],
        },
    )

    out = generate_review_memory_report(as_of_date="2026-03-02", write=True)

    assert out["status"] == "ok"
    assert out["summary"]["case_count"] == 2
    assert out["summary"]["source_lane_priority_order"] == ["real", "paper", "backfill", "replay"]
    assert out["summary"]["research_candidate_pattern_count"] == 0
    assert out["pattern_memory"][0]["code"] == "low_conviction_or_no_valid_order"
    assert out["pattern_memory"][0]["first_hit_date"] == "2026-03-01"
    assert out["pattern_memory"][0]["hit_count"] == 2
    assert out["pattern_memory"][0]["dominant_source_lane"] == "real"
    assert out["pattern_memory"][0]["real_hit_count"] == 1
    assert out["pattern_memory"][0]["paper_hit_count"] == 1
    assert out["pattern_memory"][0]["research_hit_count"] == 0
    assert out["pattern_memory"][0]["evidence_strength"] == "real_supported"
    assert out["pattern_memory"][0]["evidence_mode"] == "formal_candidate"
    assert out["pattern_memory"][0]["promotion_status"] == "promoted_warning"
    assert out["pattern_memory"][0]["research_candidate"] is False
    assert out["pattern_memory"][0]["responsibility_layer"] == "upstream_selection"
    assert out["pattern_memory"][0]["owner_module"] == "zservices/training/stock_selection_quality_service.py"
    assert out["active_experience_warnings"][0]["code"] == "low_conviction_or_no_valid_order"
    assert out["active_experience_warnings"][0]["research_candidate"] is False
    assert out["active_experience_warnings"][0]["responsibility_layer"] == "upstream_selection"
    assert out["active_experience_warnings"][0]["evidence_mode"] == "formal_candidate"
    assert (review_root / "review_memory_last.json").exists()
    assert set(out["input_sources"].keys()) == {"review_case_pack_last", "review_case_pack_history_dir"}


def test_review_memory_marks_replay_only_patterns_as_research_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-03__replay__1.json",
        {
            "case_meta": {"case_id": "2026-03-03__replay", "as_of_date": "2026-03-03", "source_lane": "replay"},
            "market_plan_summary": {"market_env": {"environment": "bear"}},
            "local_hypothesis_candidates": [
                {"code": "similar_history_probability_market_high_confidence", "confidence": "low", "evidence": ["history risk"]},
            ],
        },
    )

    out = generate_review_memory_report(as_of_date="2026-03-03", write=False)

    assert out["summary"]["research_candidate_pattern_count"] == 1
    assert out["case_memory_recent"][0]["is_research_candidate"] is True
    assert out["pattern_memory"][0]["dominant_source_lane"] == "replay"
    assert out["pattern_memory"][0]["first_hit_date"] == "2026-03-03"
    assert out["pattern_memory"][0]["real_hit_count"] == 0
    assert out["pattern_memory"][0]["paper_hit_count"] == 0
    assert out["pattern_memory"][0]["research_hit_count"] == 1
    assert out["pattern_memory"][0]["evidence_strength"] == "research_only"
    assert out["pattern_memory"][0]["evidence_mode"] == "diagnostic"
    assert out["pattern_memory"][0]["promotion_status"] == "candidate"
    assert out["pattern_memory"][0]["research_candidate"] is True
    assert out["active_experience_warnings"][0]["source_lane"] == "replay"
    assert out["active_experience_warnings"][0]["research_candidate"] is True
    assert out["active_experience_warnings"][0]["responsibility_layer"] == "cognitive_review"


def test_review_memory_tracks_paper_and_real_validation_levels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-04__paper__1.json",
        {
            "case_meta": {"case_id": "2026-03-04__paper", "as_of_date": "2026-03-04", "source_lane": "paper"},
            "market_plan_summary": {"market_env": {"environment": "sideways"}},
            "local_hypothesis_candidates": [
                {"code": "paper_execution_gap", "confidence": "medium", "evidence": ["paper slip"]},
            ],
        },
    )
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-05__real__1.json",
        {
            "case_meta": {"case_id": "2026-03-05__real", "as_of_date": "2026-03-05", "source_lane": "real"},
            "market_plan_summary": {"market_env": {"environment": "bull"}},
            "local_hypothesis_candidates": [
                {"code": "trade_gate_blocked", "confidence": "high", "evidence": ["gate stop"]},
            ],
        },
    )

    out = generate_review_memory_report(as_of_date="2026-03-05", write=False)
    rows = {str(item["code"]): item for item in out["pattern_memory"]}

    assert rows["paper_execution_gap"]["paper_hit_count"] == 1
    assert rows["paper_execution_gap"]["real_hit_count"] == 0
    assert rows["paper_execution_gap"]["research_hit_count"] == 0
    assert rows["paper_execution_gap"]["evidence_strength"] == "paper_supported"
    assert rows["paper_execution_gap"]["evidence_mode"] == "shadow"
    assert rows["paper_execution_gap"]["promotion_status"] == "paper_validated"

    assert rows["trade_gate_blocked"]["paper_hit_count"] == 0
    assert rows["trade_gate_blocked"]["real_hit_count"] == 1
    assert rows["trade_gate_blocked"]["research_hit_count"] == 0
    assert rows["trade_gate_blocked"]["evidence_strength"] == "real_supported"
    assert rows["trade_gate_blocked"]["evidence_mode"] == "formal_candidate"
    assert rows["trade_gate_blocked"]["promotion_status"] == "real_validated"


def test_review_memory_absorbs_held_action_issue_via_review_case_pack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-06__real__held.json",
        {
            "case_meta": {"case_id": "2026-03-06__real__held", "as_of_date": "2026-03-06", "source_lane": "real"},
            "market_plan_summary": {"market_env": {"environment": "sideways"}},
            "local_hypothesis_candidates": [
                {
                    "code": "held_positions_reduce_exit_pressure",
                    "confidence": "high",
                    "evidence": ["reduce_exit_count=3"],
                }
            ],
        },
    )

    out = generate_review_memory_report(as_of_date="2026-03-06", write=False)
    row = next(item for item in out["pattern_memory"] if str(item.get("code") or "") == "held_positions_reduce_exit_pressure")

    assert row["responsibility_layer"] == "execution_constraints"
    assert row["owner_module"] == "zservices/preflight/held_action_score_report_service.py"
    assert row["evidence_mode"] == "formal_candidate"


def test_review_memory_missing_case_pack_still_writes_history_when_write_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"

    out = generate_review_memory_report(as_of_date="2026-03-05", write=True)

    assert out["status"] == "missing_review_case_pack"
    assert (review_root / "review_memory_last.json").exists()
    history_files = list((review_root / "review_memory_history").glob("2026-03-05__*.json"))
    assert history_files


def test_review_memory_reads_only_review_case_pack_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-06__real__1.json",
        {
            "case_meta": {"case_id": "2026-03-06__real", "as_of_date": "2026-03-06", "source_lane": "real"},
            "market_plan_summary": {"market_env": {"environment": "bull"}},
            "local_hypothesis_candidates": [{"code": "trade_gate_blocked"}],
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"summary": "should_not_be_read"})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "pass"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok"})

    visited: list[str] = []

    def _recording_try_read_json(path: Path) -> dict[str, Any] | None:
        visited.append(Path(path).as_posix())
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None

    out = generate_review_memory_report(
        as_of_date="2026-03-06",
        write=False,
        read_json=_recording_try_read_json,
    )

    assert out["status"] == "ok"
    assert visited
    assert all("review_case_pack" in path for path in visited)
    assert not any("trading_plan_offline_eval_last.json" in path for path in visited)
    assert not any("promotion_evidence_last.json" in path for path in visited)
    assert not any("paper_trading_feedback_last.json" in path for path in visited)

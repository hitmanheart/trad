"""
文件路径：tests/unit/test_review_memory_service.py
文件名：test_review_memory_service.py
文件职责：验证长期记忆只读取 review_case_pack，并稳定产出活跃经验提醒。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight.review_memory_service import generate_review_memory_report


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _mapping_rows(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [_mapping_or_empty(item) for item in value if isinstance(item, Mapping)]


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
    summary = _mapping_or_empty(out.get("summary"))
    pattern_memory = _mapping_rows(out.get("pattern_memory"))
    active_warnings = _mapping_rows(out.get("active_experience_warnings"))
    assert pattern_memory
    assert active_warnings
    pattern = pattern_memory[0]
    warning = active_warnings[0]
    assert summary.get("case_count") == 2
    assert summary.get("source_lane_priority_order") == ["real", "paper", "backfill", "replay"]
    assert summary.get("research_candidate_pattern_count") == 0
    assert pattern.get("code") == "low_conviction_or_no_valid_order"
    assert pattern.get("first_hit_date") == "2026-03-01"
    assert pattern.get("hit_count") == 2
    assert pattern.get("dominant_source_lane") == "real"
    assert pattern.get("real_hit_count") == 1
    assert pattern.get("paper_hit_count") == 1
    assert pattern.get("research_hit_count") == 0
    assert pattern.get("evidence_strength") == "real_supported"
    assert pattern.get("evidence_mode") == "formal_candidate"
    assert pattern.get("promotion_status") == "promoted_warning"
    assert pattern.get("research_candidate") is False
    assert pattern.get("responsibility_layer") == "upstream_selection"
    assert pattern.get("owner_module") == "zservices/training/stock_selection_quality_service.py"
    assert warning.get("code") == "low_conviction_or_no_valid_order"
    assert warning.get("research_candidate") is False
    assert warning.get("responsibility_layer") == "upstream_selection"
    assert warning.get("evidence_mode") == "formal_candidate"
    assert (review_root / "review_memory_last.json").exists()
    input_sources = _mapping_or_empty(out.get("input_sources"))
    assert set(input_sources) == {"review_case_pack_last", "review_case_pack_history_dir"}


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

    summary = _mapping_or_empty(out.get("summary"))
    case_memory = _mapping_rows(out.get("case_memory_recent"))
    pattern_memory = _mapping_rows(out.get("pattern_memory"))
    active_warnings = _mapping_rows(out.get("active_experience_warnings"))
    assert case_memory
    assert pattern_memory
    assert active_warnings
    case = case_memory[0]
    pattern = pattern_memory[0]
    warning = active_warnings[0]
    assert summary.get("research_candidate_pattern_count") == 1
    assert case.get("is_research_candidate") is True
    assert pattern.get("dominant_source_lane") == "replay"
    assert pattern.get("first_hit_date") == "2026-03-03"
    assert pattern.get("real_hit_count") == 0
    assert pattern.get("paper_hit_count") == 0
    assert pattern.get("research_hit_count") == 1
    assert pattern.get("evidence_strength") == "research_only"
    assert pattern.get("evidence_mode") == "diagnostic"
    assert pattern.get("promotion_status") == "candidate"
    assert pattern.get("research_candidate") is True
    assert warning.get("source_lane") == "replay"
    assert warning.get("research_candidate") is True
    assert warning.get("responsibility_layer") == "cognitive_review"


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
    pattern_memory = _mapping_rows(out.get("pattern_memory"))
    rows = {str(item.get("code") or ""): item for item in pattern_memory}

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
    row = next(
        item
        for item in _mapping_rows(out.get("pattern_memory"))
        if str(item.get("code") or "") == "held_positions_reduce_exit_pressure"
    )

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

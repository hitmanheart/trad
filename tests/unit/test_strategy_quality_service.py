"""
文件路径：tests/unit/test_strategy_quality_service.py
文件名：test_strategy_quality_service.py
文件职责：验证策略质量摘要只读取 review_case_pack，并给出当前主因焦点。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

import pytest

from zservices.preflight.strategy_quality_service import (
    StrategyQualityReport,
    generate_strategy_quality_report,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_strategy_quality_public_return_contract_is_typed() -> None:
    assert get_type_hints(generate_strategy_quality_report)["return"] is StrategyQualityReport


def test_strategy_quality_report_summarizes_top_issue_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-01__real__1.json",
        {
            "case_meta": {"case_id": "2026-03-01__real", "as_of_date": "2026-03-01", "source_lane": "real"},
            "local_hypothesis_candidates": [
                {"code": "low_conviction_or_no_valid_order"},
                {"code": "trade_gate_blocked"},
            ],
        },
    )
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-02__paper__1.json",
        {
            "case_meta": {"case_id": "2026-03-02__paper", "as_of_date": "2026-03-02", "source_lane": "paper"},
            "local_hypothesis_candidates": [
                {"code": "low_conviction_or_no_valid_order"},
            ],
        },
    )

    out = generate_strategy_quality_report(as_of_date="2026-03-02", write=True)

    assert out["status"] == "ok"
    assert out["summary"]["case_count"] == 2
    assert out["summary"]["source_lane_priority_order"] == ["real", "paper", "backfill", "replay"]
    assert out["summary"]["research_candidate_issue_count"] == 0
    assert out["summary"]["primary_focus_code"] == "low_conviction_or_no_valid_order"
    assert out["top_issue_codes"][0]["hit_count"] == 2
    assert out["top_issue_codes"][0]["dominant_source_lane"] == "real"
    assert out["top_issue_codes"][0]["research_candidate"] is False
    assert out["top_issue_codes"][0]["responsibility_layer"] == "upstream_selection"
    assert out["top_issue_codes"][0]["owner_module"] == "zservices/training/stock_selection_quality_service.py"
    assert out["top_issue_codes"][0]["evidence_mode"] == "formal_candidate"
    assert (review_root / "strategy_quality_last.json").exists()
    assert set(out["input_sources"].keys()) == {"review_case_pack_last", "review_case_pack_history_dir"}


def test_strategy_quality_marks_research_candidate_issue_when_only_from_backfill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-04__backfill__1.json",
        {
            "case_meta": {"case_id": "2026-03-04__backfill", "as_of_date": "2026-03-04", "source_lane": "backfill"},
            "local_hypothesis_candidates": [
                {"code": "similar_history_probability_market_high_confidence"},
            ],
        },
    )

    out = generate_strategy_quality_report(as_of_date="2026-03-04", write=False)

    assert out["summary"]["research_candidate_issue_count"] == 1
    assert out["recent_case_digest"][0]["is_research_candidate"] is True
    assert out["top_issue_codes"][0]["dominant_source_lane"] == "backfill"
    assert out["top_issue_codes"][0]["research_candidate"] is True
    assert out["top_issue_codes"][0]["evidence_mode"] == "diagnostic"


def test_strategy_quality_missing_case_pack_still_writes_history_when_write_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"

    out = generate_strategy_quality_report(as_of_date="2026-03-05", write=True)

    assert out["status"] == "missing_review_case_pack"
    assert (review_root / "strategy_quality_last.json").exists()
    history_files = list((review_root / "strategy_quality_history").glob("2026-03-05__*.json"))
    assert history_files


def test_strategy_quality_reads_only_review_case_pack_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "test" / "review"
    _write_json(
        review_root / "review_case_pack_history" / "2026-03-06__real__1.json",
        {
            "case_meta": {"case_id": "2026-03-06__real", "as_of_date": "2026-03-06", "source_lane": "real"},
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

    out = generate_strategy_quality_report(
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

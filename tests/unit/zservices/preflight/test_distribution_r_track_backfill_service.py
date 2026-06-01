"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_backfill_service.py
文件名：test_distribution_r_track_backfill_service.py
文件职责：验证 `P2-R1` history backfill 能串起 snapshot/fact/observation candidate/phase5 的最小 research-only 长窗闭环。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_backfill_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_backfill,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_structure_intent_history(root: Path, trade_date: str, symbol_scores: dict[str, float]) -> None:
    path = (
        root
        / "runtime_data"
        / "tmp"
        / "structure_intent_fullscope"
        / "structure_intent_report_history"
        / f"{trade_date}__demo.json"
    )
    symbol_map = {
        symbol: {
            "structure_scores": {"distribution_risk_score": score},
            "structure_label": "distribution",
            "risk_flags": ["high_distribution"] if score >= 0.6 else [],
            "context_tags": ["demo"],
            "row_status": "ok",
            "freshness_days": 0,
        }
        for symbol, score in symbol_scores.items()
    }
    _write_json(
        path,
        {
            "research_only": True,
            "formal_use_allowed": False,
            "generated_at": f"{trade_date}T08:00:00+08:00",
            "results": {"windows": [{"trade_date": trade_date, "symbol_readout_map": symbol_map}]},
        },
    )


def _selection_snapshot(as_of_date: str, selected_symbols: list[str]) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": list(selected_symbols)},
            "trend": {"selected_symbols": list(selected_symbols[-1:])},
        },
    }


def test_generate_distribution_r_track_backfill_builds_research_chain(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "stock_selection_history" / "2026-05-28_stock_selection_by_trader.json",
        _selection_snapshot("2026-05-28", ["AAA.SZ", "BBB.SZ"]),
    )
    _write_json(
        runtime_root / "stock_selection_history" / "2026-05-29_stock_selection_by_trader.json",
        _selection_snapshot("2026-05-29", ["CCC.SZ", "DDD.SZ"]),
    )
    _write_structure_intent_history(tmp_path, "2026-05-28", {"AAA.SZ": 0.92, "BBB.SZ": 0.10})
    _write_structure_intent_history(tmp_path, "2026-05-29", {"CCC.SZ": 0.90, "DDD.SZ": 0.12})

    out = generate_distribution_r_track_backfill(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_r_track",
        as_of_date="2026-05-29",
        max_windows=2,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["summary"]["processed_window_count"] == 2
    assert out["summary"]["candidate_ready_count"] == 2
    assert out["summary"]["final_fact_refresh_status"] == "ready"
    assert out["summary"]["final_fact_refresh_as_of_date"] == "2026-05-29"
    assert out["summary"]["row_count_total"] == 6
    assert float(out["summary"]["feature_non_null_rate"]["distribution_risk_score"] or 0.0) == 1.0
    assert float(out["summary"]["feature_non_null_rate"]["rolling_3d_distribution_risk_score_mean"] or 0.0) == 1.0
    fact_last = json.loads((runtime_root / "distribution_risk_fact_last.json").read_text(encoding="utf-8"))
    assert fact_last["l2_second_stage_candidate_evidence"]["status"] != "skipped_in_backfill_light_mode"
    assert (runtime_root / "research" / "distribution_r_track" / "distribution_r_track_backfill_last.json").exists()
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_ablation_pre_review_last.json"
    ).exists()
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_no_write_ablation_readout_last.json"
    ).exists()
    assert (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json"
    ).exists()
    assert (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").exists()
    phase5_payload = json.loads(
        (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").read_text(
            encoding="utf-8"
        )
    )
    assert phase5_payload["track_reviews"]["r_track"]["promotion_view"] == "candidate_ready_for_isolated_ablation"
    pre_review_payload = json.loads(
        (
            runtime_root
            / "research"
            / "distribution_r_track"
            / "distribution_r_track_isolated_ablation_pre_review_last.json"
        ).read_text(encoding="utf-8")
    )
    assert pre_review_payload["review_summary"]["review_status"] == "stay_coverage_only"
    no_write_readout_payload = json.loads(
        (
            runtime_root
            / "research"
            / "distribution_r_track"
            / "distribution_r_track_no_write_ablation_readout_last.json"
        ).read_text(encoding="utf-8")
    )
    assert no_write_readout_payload["verdict"]["status"] == "stay_no_write_research_only"
    assert out["no_write_ablation_readout"]["verdict_status"] == "stay_no_write_research_only"
    isolated_training_spec_payload = json.loads(
        (
            runtime_root
            / "research"
            / "distribution_r_track"
            / "distribution_r_track_isolated_training_spec_review_last.json"
        ).read_text(encoding="utf-8")
    )
    assert isolated_training_spec_payload["status"] == "isolated_training_spec_blocked"
    assert out["isolated_training_spec_review"]["ready_for_isolated_training_spec"] is False

"""
文件路径：tests/unit/zservices/preflight/test_distribution_s_track_backfill_service.py
文件名：test_distribution_s_track_backfill_service.py
文件职责：验证 `P2-S1` history backfill 能串起 snapshot/fact/selector compare/phase5 的最小 research-only 长窗闭环。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_s_track_backfill_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_s_track_backfill,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def _write_stock_daily_csv(root: Path, trade_date: str, rows: list[str]) -> None:
    path = root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily" / f"{trade_date.replace('-', '')}_stock_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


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


def test_generate_distribution_s_track_backfill_builds_research_chain(tmp_path: Path) -> None:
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

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-28,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": [
            "2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-29,CCC.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-29,DDD.SZ,10,10.1,9.9,10,0,1,1",
        ],
        "2026-06-01": [
            "2026-06-01,AAA.SZ,9,9.1,8.9,9,0,1,1",
            "2026-06-01,BBB.SZ,10.5,10.6,10.4,10.5,0,1,1",
            "2026-06-01,CCC.SZ,9,9.1,8.9,9,0,1,1",
            "2026-06-01,DDD.SZ,10.4,10.5,10.3,10.4,0,1,1",
        ],
        "2026-06-02": [
            "2026-06-02,AAA.SZ,9,9.1,8.9,9,0,1,1",
            "2026-06-02,BBB.SZ,10.8,10.9,10.7,10.8,0,1,1",
            "2026-06-02,CCC.SZ,9,9.1,8.9,9,0,1,1",
            "2026-06-02,DDD.SZ,10.6,10.7,10.5,10.6,0,1,1",
        ],
        "2026-06-03": [
            "2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1",
            "2026-06-03,BBB.SZ,11,11.1,10.9,11,0,1,1",
            "2026-06-03,CCC.SZ,8.9,9.0,8.8,8.9,0,1,1",
            "2026-06-03,DDD.SZ,10.8,10.9,10.7,10.8,0,1,1",
        ],
        "2026-06-04": [
            "2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1",
            "2026-06-04,BBB.SZ,11.2,11.3,11.1,11.2,0,1,1",
            "2026-06-04,CCC.SZ,8.8,8.9,8.7,8.8,0,1,1",
            "2026-06-04,DDD.SZ,11.0,11.1,10.9,11.0,0,1,1",
        ],
        "2026-06-05": [
            "2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1",
            "2026-06-05,BBB.SZ,11.4,11.5,11.3,11.4,0,1,1",
            "2026-06-05,CCC.SZ,8.7,8.8,8.6,8.7,0,1,1",
            "2026-06-05,DDD.SZ,11.2,11.3,11.1,11.2,0,1,1",
        ],
        "2026-06-08": [
            "2026-06-08,CCC.SZ,8.6,8.7,8.5,8.6,0,1,1",
            "2026-06-08,DDD.SZ,11.4,11.5,11.3,11.4,0,1,1",
        ],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_s_track_backfill(
        runtime_root=runtime_root,
        repo_root=tmp_path,
        output_root=_research_root_under(runtime_root),
        as_of_date="2026-05-29",
        max_windows=2,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["summary"]["processed_window_count"] == 2
    assert out["summary"]["compare_ready_count"] == 2
    assert out["summary"]["final_fact_refresh_status"] == "ready"
    assert out["summary"]["final_fact_refresh_as_of_date"] == "2026-05-29"
    assert out["summary"]["actionable_window_count"] == 2
    assert out["summary"]["improved_window_count"] == 2
    assert out["summary"]["downweighted_actionable_window_count"] == 2
    assert out["summary"]["downweighted_improved_window_count"] == 2
    assert out["summary"]["risk_downweighted_symbol_count"] == 2
    assert out["summary"]["downweighted_candidate_count"] == 6
    assert float(out["summary"]["downweighted_effective_candidate_count"] or 0.0) > 0.0
    assert float(out["summary"]["delta_future_return_5d_mean"] or 0.0) > 0.0
    assert float(out["summary"]["delta_downweighted_vs_baseline_future_return_5d_mean"] or 0.0) > 0.0
    assert all("delta_downweighted_vs_baseline_future_return_5d_mean" in row for row in out["run_rows"])
    fact_last = json.loads((runtime_root / "distribution_risk_fact_last.json").read_text(encoding="utf-8"))
    assert fact_last["l2_second_stage_candidate_evidence"]["status"] != "skipped_in_backfill_light_mode"
    assert (runtime_root / "research" / "distribution_s_track" / "distribution_s_track_backfill_last.json").exists()
    assert (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").exists()
    phase5_payload = json.loads(
        (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").read_text(
            encoding="utf-8"
        )
    )
    assert phase5_payload["track_reviews"]["s_track"]["promotion_view"] == "positive_research_signal_but_sample_thin"

"""
文件路径：tests/unit/zservices/preflight/test_distribution_d_track_backfill_service.py
文件名：test_distribution_d_track_backfill_service.py
文件职责：验证 `P2-D1` history backfill 能串起 snapshot/fact/held-exit compare/phase5 的最小 research-only 长窗闭环。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_d_track_backfill_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_d_track_backfill,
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


def _account_snapshot(as_of_date: str, held_symbols: list[str]) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "positions": {
            symbol: {"shares_total": 100.0, "sellable_shares": 100.0}
            for symbol in held_symbols
        },
    }


def test_generate_distribution_d_track_backfill_builds_research_chain(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "accounting" / "account_snapshot_history" / "2026-05-28_account_snapshot.json",
        _account_snapshot("2026-05-28", ["AAA.SZ", "BBB.SZ"]),
    )
    _write_json(
        runtime_root / "accounting" / "account_snapshot_history" / "2026-05-29_account_snapshot.json",
        _account_snapshot("2026-05-29", ["CCC.SZ", "DDD.SZ"]),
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
            "2026-06-01,AAA.SZ,9.0,9.1,8.9,9.0,0,1,1",
            "2026-06-01,BBB.SZ,10.5,10.6,10.4,10.5,0,1,1",
            "2026-06-01,CCC.SZ,9.1,9.2,9.0,9.1,0,1,1",
            "2026-06-01,DDD.SZ,10.4,10.5,10.3,10.4,0,1,1",
        ],
        "2026-06-02": [
            "2026-06-02,AAA.SZ,8.9,9.0,8.8,8.9,0,1,1",
            "2026-06-02,BBB.SZ,10.7,10.8,10.6,10.7,0,1,1",
            "2026-06-02,CCC.SZ,8.9,9.0,8.8,8.9,0,1,1",
            "2026-06-02,DDD.SZ,10.6,10.7,10.5,10.6,0,1,1",
        ],
        "2026-06-03": [
            "2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1",
            "2026-06-03,BBB.SZ,10.9,11.0,10.8,10.9,0,1,1",
            "2026-06-03,CCC.SZ,8.8,8.9,8.7,8.8,0,1,1",
            "2026-06-03,DDD.SZ,10.8,10.9,10.7,10.8,0,1,1",
        ],
        "2026-06-04": [
            "2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1",
            "2026-06-04,BBB.SZ,11.1,11.2,11.0,11.1,0,1,1",
            "2026-06-04,CCC.SZ,8.7,8.8,8.6,8.7,0,1,1",
            "2026-06-04,DDD.SZ,11.0,11.1,10.9,11.0,0,1,1",
        ],
        "2026-06-05": [
            "2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1",
            "2026-06-05,BBB.SZ,11.3,11.4,11.2,11.3,0,1,1",
            "2026-06-05,CCC.SZ,8.6,8.7,8.5,8.6,0,1,1",
            "2026-06-05,DDD.SZ,11.2,11.3,11.1,11.2,0,1,1",
        ],
        "2026-06-08": [
            "2026-06-08,CCC.SZ,8.5,8.6,8.4,8.5,0,1,1",
            "2026-06-08,DDD.SZ,11.4,11.5,11.3,11.4,0,1,1",
        ],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_d_track_backfill(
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
    assert float(out["summary"]["delta_future_return_5d_mean"] or 0.0) < 0.0
    fact_last = json.loads((runtime_root / "distribution_risk_fact_last.json").read_text(encoding="utf-8"))
    assert fact_last["l2_second_stage_candidate_evidence"]["status"] != "skipped_in_backfill_light_mode"
    assert (_research_root_under(runtime_root) / "distribution_d_track_backfill_last.json").exists()
    assert (
        runtime_root
        / "research"
        / "distribution_d_track"
        / "distribution_d_track_formal_pre_review_last.json"
    ).exists()
    assert (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").exists()
    phase5_payload = json.loads(
        (runtime_root / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json").read_text(
            encoding="utf-8"
        )
    )
    assert phase5_payload["track_reviews"]["d_track"]["promotion_view"] == "positive_research_signal_but_sample_thin"
    formal_pre_review_payload = json.loads(
        (
            runtime_root
            / "research"
            / "distribution_d_track"
            / "distribution_d_track_formal_pre_review_last.json"
        ).read_text(encoding="utf-8")
    )
    assert formal_pre_review_payload["review_summary"]["review_status"] == "stay_research_only"
    assert out["formal_pre_review"]["review_status"] == "stay_research_only"


def test_generate_distribution_d_track_backfill_includes_reset_archive_windows_without_overwriting_formal_dates(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    reset_hist = (
        runtime_root
        / "reset_archives"
        / "trading_reset_demo"
        / "runtime_data__accounting"
        / "account_snapshot_history"
    )
    _write_json(
        runtime_root / "accounting" / "account_snapshot_history" / "2026-05-29_account_snapshot.json",
        _account_snapshot("2026-05-29", ["AAA.SZ"]),
    )
    _write_json(
        reset_hist / "2026-05-28_account_snapshot.json",
        _account_snapshot("2026-05-28", ["CCC.SZ"]),
    )
    _write_json(
        reset_hist / "2026-05-29_account_snapshot.json",
        _account_snapshot("2026-05-29", ["ZZZ.SZ"]),
    )
    _write_structure_intent_history(tmp_path, "2026-05-28", {"CCC.SZ": 0.90})
    _write_structure_intent_history(tmp_path, "2026-05-29", {"AAA.SZ": 0.92})

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-28,CCC.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,CCC.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9.1,9.2,9.0,9.1,0,1,1", "2026-06-01,CCC.SZ,9.1,9.2,9.0,9.1,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,8.9,9.0,8.8,8.9,0,1,1", "2026-06-02,CCC.SZ,8.9,9.0,8.8,8.9,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-03,CCC.SZ,8.8,8.9,8.7,8.8,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-04,CCC.SZ,8.7,8.8,8.6,8.7,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,CCC.SZ,8.5,8.6,8.4,8.5,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_d_track_backfill(
        runtime_root=runtime_root,
        repo_root=tmp_path,
        output_root=runtime_root / "research" / "distribution_d_track",
        as_of_date="2026-05-29",
        max_windows=5,
        write=False,
    )

    assert out["summary"]["replayed_window_count"] == 2
    assert out["input_scope"]["account_snapshot_window_source_counts"]["formal_runtime/accounting/account_snapshot_history"] == 1
    assert out["input_scope"]["account_snapshot_window_source_counts"]["trading_reset_demo"] == 1
    row_by_date = {row["as_of_date"]: row for row in out["run_rows"]}
    assert row_by_date["2026-05-29"]["account_snapshot_source_kind"] == "formal_runtime"
    assert row_by_date["2026-05-28"]["account_snapshot_source_kind"] == "reset_archive"

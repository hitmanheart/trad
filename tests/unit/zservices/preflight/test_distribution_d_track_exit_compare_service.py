"""
文件路径：tests/unit/zservices/preflight/test_distribution_d_track_exit_compare_service.py
文件名：test_distribution_d_track_exit_compare_service.py
文件职责：验证 `P2-D1` research-only held/exit 风险解释与候选排序对照的最小输入、排序和 5 日后验收益口径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_d_track_exit_compare_service import (
    DEFAULT_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_d_track_exit_compare,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_OUTPUT_ROOT.relative_to("runtime_data")


def _write_stock_daily_csv(root: Path, trade_date: str, rows: list[str]) -> None:
    path = root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily" / f"{trade_date.replace('-', '')}_stock_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


def _selection_snapshot(as_of_date: str) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ", "CCC.SZ"]},
            "trend": {"selected_symbols": ["BBB.SZ"]},
        },
    }


def _account_snapshot(as_of_date: str) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "positions": {
            "AAA.SZ": {"shares_total": 100.0, "sellable_shares": 100.0},
            "BBB.SZ": {"shares_total": 100.0, "sellable_shares": 100.0},
        },
    }


def _fact_payload(as_of_date: str) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "fact_map": {
            "AAA.SZ": {
                "risk_level": "critical",
                "risk_score": 90.0,
                "confidence_level": "high",
                "confidence_score": 0.9,
                "hit_reasons": ["structure_distribution_risk_critical"],
                "source_dates": {"fact_generated_at": f"{as_of_date}T09:00:00+08:00"},
            },
            "BBB.SZ": {
                "risk_level": "medium",
                "risk_score": 45.0,
                "confidence_level": "medium",
                "confidence_score": 0.4,
                "hit_reasons": ["structure_distribution_risk_medium"],
                "source_dates": {"fact_generated_at": f"{as_of_date}T09:00:00+08:00"},
            },
            "CCC.SZ": {
                "risk_level": "low",
                "risk_score": 10.0,
                "confidence_level": "medium",
                "confidence_score": 0.4,
                "hit_reasons": [],
                "source_dates": {"fact_generated_at": f"{as_of_date}T09:00:00+08:00"},
            },
        },
    }


def test_generate_distribution_d_track_exit_compare_builds_exit_candidates_and_future_return_compare(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(runtime_root / "accounting" / "account_snapshot_last.json", _account_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of))

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-28,BBB.SZ,10,10.1,9.9,10,0,1,1", "2026-05-28,CCC.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,CCC.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9.2,9.3,9.1,9.2,0,1,1", "2026-06-01,BBB.SZ,10.4,10.5,10.3,10.4,0,1,1", "2026-06-01,CCC.SZ,10.2,10.3,10.1,10.2,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,9.0,9.1,8.9,9.0,0,1,1", "2026-06-02,BBB.SZ,10.7,10.8,10.6,10.7,0,1,1", "2026-06-02,CCC.SZ,10.4,10.5,10.3,10.4,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-03,BBB.SZ,10.9,11.0,10.8,10.9,0,1,1", "2026-06-03,CCC.SZ,10.6,10.7,10.5,10.6,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-04,BBB.SZ,11.1,11.2,11.0,11.1,0,1,1", "2026-06-04,CCC.SZ,10.8,10.9,10.7,10.8,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,BBB.SZ,11.3,11.4,11.2,11.3,0,1,1", "2026-06-05,CCC.SZ,11.0,11.1,10.9,11.0,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_d_track_exit_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["track_id"] == "d_track"
    assert out["summary"]["held_symbol_count"] == 2
    assert out["summary"]["held_exit_candidate_count"] == 1
    assert out["summary"]["held_reduce_candidate_count"] == 1
    assert out["summary"]["medium_held_reduce_hint_count"] == 1
    assert out["summary"]["medium_held_observe_only_count"] == 0
    assert float(out["summary"]["delta_future_return_5d_mean"] or 0.0) < 0.0

    first_row = out["symbol_rows"][0]
    assert first_row["symbol"] == "AAA.SZ"
    assert first_row["suggested_research_action"] == "held_exit_candidate"
    assert first_row["selected_by_traders"] == ["stable"]
    second_row = out["symbol_rows"][1]
    assert second_row["symbol"] == "BBB.SZ"
    assert second_row["suggested_research_action"] == "held_reduce_candidate"
    assert second_row["medium_held_research_hint"]["hint_level"] == "reduce_hint"
    assert second_row["medium_held_research_hint"]["reasons"] == [
        "medium_risk_score_ge_45_with_confidence_ge_0_35"
    ]
    assert (_research_root_under(runtime_root) / "distribution_d_track_exit_compare_last.json").exists()
    assert any((_research_root_under(runtime_root) / "distribution_d_track_exit_compare_history").glob("*.json"))


def test_generate_distribution_d_track_exit_compare_respects_explicit_watch_list(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(runtime_root / "accounting" / "account_snapshot_last.json", _account_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of))

    out = generate_distribution_d_track_exit_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        watch_list_symbols=["BBB.SZ"],
        write=False,
    )

    assert out["selection_scope"]["watch_list_mode"] == "explicit_watch_list"
    assert out["summary"]["watch_list_count"] == 1
    assert [row["symbol"] for row in out["symbol_rows"]] == ["BBB.SZ"]
    assert out["symbol_rows"][0]["suggested_research_action"] == "held_reduce_candidate"


def test_generate_distribution_d_track_exit_compare_keeps_weak_medium_held_as_observe_only(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(
        runtime_root / "accounting" / "account_snapshot_last.json",
        {
            "as_of_date": as_of,
            "positions": {
                "DDD.SZ": {"shares_total": 100.0, "sellable_shares": 100.0},
            },
        },
    )
    _write_json(
        runtime_root / "distribution_risk_fact_last.json",
        {
            "as_of_date": as_of,
            "fact_map": {
                "DDD.SZ": {
                    "risk_level": "medium",
                    "risk_score": 35.0,
                    "confidence_level": "low",
                    "confidence_score": 0.25,
                    "hit_reasons": ["structure_distribution_risk_medium"],
                    "source_dates": {"fact_generated_at": f"{as_of}T09:00:00+08:00"},
                },
            },
        },
    )

    out = generate_distribution_d_track_exit_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        watch_list_symbols=["DDD.SZ"],
        write=False,
    )

    row = out["symbol_rows"][0]
    assert row["symbol"] == "DDD.SZ"
    assert row["has_position"] is True
    assert row["risk_level"] == "medium"
    assert row["suggested_research_action"] == "observe"
    assert row["medium_held_research_hint"]["hint_level"] == "observe_only"
    assert row["medium_held_research_hint"]["reasons"] == []
    assert out["summary"]["held_reduce_candidate_count"] == 0
    assert out["summary"]["medium_held_reduce_hint_count"] == 0
    assert out["summary"]["medium_held_observe_only_count"] == 1


def test_generate_distribution_d_track_exit_compare_supports_explicit_account_snapshot_root(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    custom_account_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(custom_account_root / f"{as_of}_account_snapshot.json", _account_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of))

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-28,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9.2,9.3,9.1,9.2,0,1,1", "2026-06-01,BBB.SZ,10.4,10.5,10.3,10.4,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,9.0,9.1,8.9,9.0,0,1,1", "2026-06-02,BBB.SZ,10.7,10.8,10.6,10.7,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-03,BBB.SZ,10.9,11.0,10.8,10.9,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-04,BBB.SZ,11.1,11.2,11.0,11.1,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,BBB.SZ,11.3,11.4,11.2,11.3,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_d_track_exit_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        account_snapshot_root=custom_account_root,
        write=False,
    )

    assert out["status"] == "ready"
    assert out["summary"]["held_symbol_count"] == 2
    assert out["input_sources"]["account_snapshot_root"].endswith("sandbox/accounting/account_snapshot_history")

"""
文件路径：tests/unit/zservices/preflight/test_distribution_t_track_backfill_service.py
文件名：test_distribution_t_track_backfill_service.py
文件职责：验证 `T轨` history backfill 能串起 snapshot/fact/adjustment/long_eval/phase5/formal_pre_review 的最小 research-only 闭环。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_t_track_backfill_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_t_track_backfill,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_stock_daily_csv(root: Path, trade_date: str, rows: list[str]) -> None:
    path = root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily" / f"{trade_date.replace('-', '')}_stock_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


def _write_dragon_tiger_csv(root: Path, trade_date: str) -> None:
    path = root / "trad_data" / "unified" / "raw" / "dragon_tiger" / f"{trade_date.replace('-', '')}_dragon_tiger.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("trade_date,ts_code\n", encoding="utf-8")


def _write_calendar(root: Path) -> None:
    path = root / "trad_data" / "unified" / "trading_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "cal_date,is_open",
                "20260527,1",
                "20260528,1",
                "20260529,1",
                "20260601,1",
                "20260602,1",
                "20260603,1",
                "20260604,1",
                "20260605,1",
                "20260608,1",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _write_structure_intent_history(root: Path, trade_date: str, symbol: str, score: float) -> None:
    path = (
        root
        / "runtime_data"
        / "tmp"
        / "structure_intent_fullscope"
        / "structure_intent_report_history"
        / f"{trade_date}__demo.json"
    )
    _write_json(
        path,
        {
            "research_only": True,
            "formal_use_allowed": False,
            "generated_at": f"{trade_date}T08:00:00+08:00",
            "results": {
                "windows": [
                    {
                        "trade_date": trade_date,
                        "symbol_readout_map": {
                            symbol: {
                                "structure_scores": {"distribution_risk_score": score},
                                "structure_label": "distribution",
                                "risk_flags": ["high_distribution"],
                                "context_tags": ["demo"],
                                "row_status": "ok",
                                "freshness_days": 0,
                            }
                        },
                    }
                ]
            },
        },
    )


def _write_plan(root: Path, plan_date: str, symbol: str, target_position: float) -> None:
    _write_json(
        root / "reports" / "trader_plans" / plan_date / "trading_plan_baseline.json",
        {
            "plan_metadata": {"generated_at": f"{plan_date}T17:30:00+08:00"},
            "signals": [{"symbol": symbol, "target_position": target_position, "current_position": 0.0}],
            "trading_plan": {"orders": [], "status": "ok"},
        },
    )


def test_generate_distribution_t_track_backfill_builds_research_chain(tmp_path: Path) -> None:
    _write_calendar(tmp_path)
    _write_plan(tmp_path, "2026-05-28", "AAA.SZ", 0.3)
    _write_plan(tmp_path, "2026-05-29", "BBB.SZ", 0.5)
    _write_structure_intent_history(tmp_path, "2026-05-27", "AAA.SZ", 0.90)
    _write_structure_intent_history(tmp_path, "2026-05-28", "BBB.SZ", 0.88)
    _write_dragon_tiger_csv(tmp_path, "2026-05-27")
    _write_dragon_tiger_csv(tmp_path, "2026-05-28")

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9.0,9.1,8.9,9.0,0,1,1", "2026-06-01,BBB.SZ,9.6,9.7,9.5,9.6,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-02,BBB.SZ,9.4,9.5,9.3,9.4,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-03,BBB.SZ,9.3,9.4,9.2,9.3,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.6,8.7,8.5,8.6,0,1,1", "2026-06-04,BBB.SZ,9.2,9.3,9.1,9.2,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,BBB.SZ,9.1,9.2,9.0,9.1,0,1,1"],
        "2026-06-08": ["2026-06-08,AAA.SZ,8.4,8.5,8.3,8.4,0,1,1", "2026-06-08,BBB.SZ,9.0,9.1,8.9,9.0,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_t_track_backfill(
        runtime_root=tmp_path / "runtime_data",
        plan_root=tmp_path / "reports" / "trader_plans",
        repo_root=tmp_path,
        output_root=tmp_path / "runtime_data" / "research" / "distribution_t_track",
        as_of_date="2026-05-29",
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["summary"]["processed_plan_date_count"] == 2
    assert out["summary"]["adjustment_ready_count"] == 2
    assert out["summary"]["final_fact_refresh_status"] == "ready"
    assert out["summary"]["final_fact_refresh_as_of_date"] == "2026-05-28"
    assert out["summary"]["long_window_replayed_window_count"] == 2
    assert out["summary"]["long_window_actionable_window_count"] == 2
    assert out["summary"]["phase5_t_track_promotion_view"] == "positive_research_signal_but_sample_thin"
    assert out["summary"]["formal_pre_review_status"] == "stay_research_only"
    assert "no_adjustment_reason_codes" in out["run_rows"][0]
    assert (tmp_path / "runtime_data" / "distribution_plan_adjustment_last.json").exists()
    fact_last = json.loads((tmp_path / "runtime_data" / "distribution_risk_fact_last.json").read_text(encoding="utf-8"))
    assert fact_last["l2_second_stage_candidate_evidence"]["status"] != "skipped_in_backfill_light_mode"
    assert any((tmp_path / "runtime_data" / "distribution_plan_adjustment_history").glob("*.json"))
    assert (
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_t_track"
        / "distribution_t_track_long_window_eval_last.json"
    ).exists()
    assert (
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_phase5"
        / "distribution_phase5_gate_review_last.json"
    ).exists()
    assert (
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_t_track"
        / "distribution_t_track_formal_pre_review_last.json"
    ).exists()


def test_generate_distribution_t_track_backfill_keeps_enough_adjustment_history_for_eval(tmp_path: Path) -> None:
    _write_calendar(tmp_path)
    _write_plan(tmp_path, "2026-05-28", "AAA.SZ", 0.3)
    _write_plan(tmp_path, "2026-05-29", "BBB.SZ", 0.5)
    _write_structure_intent_history(tmp_path, "2026-05-27", "AAA.SZ", 0.90)
    _write_structure_intent_history(tmp_path, "2026-05-28", "BBB.SZ", 0.88)
    _write_dragon_tiger_csv(tmp_path, "2026-05-27")
    _write_dragon_tiger_csv(tmp_path, "2026-05-28")

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9.0,9.1,8.9,9.0,0,1,1", "2026-06-01,BBB.SZ,9.6,9.7,9.5,9.6,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-02,BBB.SZ,9.4,9.5,9.3,9.4,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-03,BBB.SZ,9.3,9.4,9.2,9.3,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.6,8.7,8.5,8.6,0,1,1", "2026-06-04,BBB.SZ,9.2,9.3,9.1,9.2,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,BBB.SZ,9.1,9.2,9.0,9.1,0,1,1"],
        "2026-06-08": ["2026-06-08,AAA.SZ,8.4,8.5,8.3,8.4,0,1,1", "2026-06-08,BBB.SZ,9.0,9.1,8.9,9.0,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_t_track_backfill(
        runtime_root=tmp_path / "runtime_data",
        plan_root=tmp_path / "reports" / "trader_plans",
        repo_root=tmp_path,
        output_root=tmp_path / "runtime_data" / "research" / "distribution_t_track",
        as_of_date="2026-05-29",
        max_plan_windows=2,
        history_keep=1,
        write=True,
    )

    assert out["summary"]["processed_plan_date_count"] == 2
    assert out["summary"]["final_fact_refresh_status"] == "ready"
    assert out["summary"]["long_window_replayed_window_count"] == 2
    assert out["summary"]["long_window_actionable_window_count"] == 2
    assert out["summary"]["formal_pre_review_status"] == "stay_research_only"

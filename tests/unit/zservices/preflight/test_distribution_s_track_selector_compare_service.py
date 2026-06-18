"""
文件路径：tests/unit/zservices/preflight/test_distribution_s_track_selector_compare_service.py
文件名：test_distribution_s_track_selector_compare_service.py
文件职责：验证 `P2-S1` research-only selector 候选降权对照的最小输入、输出与 5 日后验收益口径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight.distribution_s_track_selector_compare_service import (
    DEFAULT_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_s_track_selector_compare,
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
            "stable": {"selected_symbols": ["AAA.SZ", "BBB.SZ"]},
            "trend": {"selected_symbols": ["BBB.SZ"]},
        },
    }


def _fact_payload(as_of_date: str) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "fact_map": {
            "AAA.SZ": {"risk_level": "high", "risk_score": 82.0},
            "BBB.SZ": {"risk_level": "low", "risk_score": 12.0},
        },
    }


def test_generate_distribution_s_track_selector_compare_drops_high_risk_candidates_and_computes_5d_returns(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of))

    daily_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-28,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9,9.1,8.9,9,0,1,1", "2026-06-01,BBB.SZ,10.5,10.6,10.4,10.5,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,9,9.1,8.9,9,0,1,1", "2026-06-02,BBB.SZ,10.8,10.9,10.7,10.8,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-03,BBB.SZ,11,11.1,10.9,11,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-04,BBB.SZ,11.2,11.3,11.1,11.2,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,BBB.SZ,11.4,11.5,11.3,11.4,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)
    assert daily_root.exists()

    out = generate_distribution_s_track_selector_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["track_id"] == "s_track"
    assert out["summary"]["baseline_candidate_count"] == 3
    assert out["summary"]["adjusted_candidate_count"] == 2
    assert out["summary"]["dropped_high_risk_count"] == 1
    assert out["summary"]["risk_downweighted_symbol_count"] == 1
    assert out["summary"]["downweighted_candidate_count"] == 3
    assert out["summary"]["downweighted_effective_candidate_count"] == pytest.approx(2.5)
    assert float(out["summary"]["delta_future_return_5d_mean"] or 0.0) > 0.0
    assert float(out["summary"]["delta_downweighted_vs_baseline_future_return_5d_mean"] or 0.0) > 0.0

    stable = out["by_trader"]["stable"]
    assert stable["baseline_symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert stable["adjusted_symbols"] == ["BBB.SZ"]
    assert stable["dropped_high_risk_symbols"] == ["AAA.SZ"]
    stable_risk_rows = {str(row["symbol"]): row for row in stable["risk_rows"]}
    assert stable_risk_rows["AAA.SZ"]["risk_weight"] == pytest.approx(0.5)
    assert stable_risk_rows["BBB.SZ"]["risk_weight"] == pytest.approx(1.0)
    assert float(stable["baseline_future_return_5d_mean"] or 0.0) < float(stable["adjusted_future_return_5d_mean"] or 0.0)
    assert float(stable["baseline_future_return_5d_mean"] or 0.0) < float(stable["downweighted_future_return_5d_mean"] or 0.0)
    assert (_research_root_under(runtime_root) / "distribution_s_track_selector_compare_last.json").exists()
    assert any((_research_root_under(runtime_root) / "distribution_s_track_selector_compare_history").glob("*.json"))


def test_generate_distribution_s_track_selector_compare_adds_research_only_soft_downweight_view(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(
        runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json",
        {
            "as_of_date": as_of,
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["AAA.SZ", "BBB.SZ", "CCC.SZ"]},
            },
        },
    )
    _write_json(
        runtime_root / "distribution_risk_fact_last.json",
        {
            "as_of_date": as_of,
            "fact_map": {
                "AAA.SZ": {"risk_level": "high", "risk_score": 82.0},
                "BBB.SZ": {"risk_level": "low", "risk_score": 12.0},
                "CCC.SZ": {"risk_level": "medium", "risk_score": 44.0},
            },
        },
    )

    rows_by_day = {
        "2026-05-28": [
            "2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-28,BBB.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-28,CCC.SZ,10,10.1,9.9,10,0,1,1",
        ],
        "2026-05-29": [
            "2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1",
            "2026-05-29,CCC.SZ,10,10.1,9.9,10,0,1,1",
        ],
        "2026-06-01": [
            "2026-06-01,AAA.SZ,9,9.1,8.9,9,0,1,1",
            "2026-06-01,BBB.SZ,10.5,10.6,10.4,10.5,0,1,1",
            "2026-06-01,CCC.SZ,10,10.1,9.9,10,0,1,1",
        ],
        "2026-06-02": [
            "2026-06-02,AAA.SZ,9,9.1,8.9,9,0,1,1",
            "2026-06-02,BBB.SZ,10.8,10.9,10.7,10.8,0,1,1",
            "2026-06-02,CCC.SZ,9.9,10.0,9.8,9.9,0,1,1",
        ],
        "2026-06-03": [
            "2026-06-03,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1",
            "2026-06-03,BBB.SZ,11,11.1,10.9,11,0,1,1",
            "2026-06-03,CCC.SZ,9.9,10.0,9.8,9.9,0,1,1",
        ],
        "2026-06-04": [
            "2026-06-04,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1",
            "2026-06-04,BBB.SZ,11.2,11.3,11.1,11.2,0,1,1",
            "2026-06-04,CCC.SZ,9.8,9.9,9.7,9.8,0,1,1",
        ],
        "2026-06-05": [
            "2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1",
            "2026-06-05,BBB.SZ,11.4,11.5,11.3,11.4,0,1,1",
            "2026-06-05,CCC.SZ,9.8,9.9,9.7,9.8,0,1,1",
        ],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_s_track_selector_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        write=False,
    )

    stable = out["by_trader"]["stable"]
    risk_rows = {str(row["symbol"]): row for row in stable["risk_rows"]}
    assert risk_rows["AAA.SZ"]["risk_weight"] == pytest.approx(0.5)
    assert risk_rows["BBB.SZ"]["risk_weight"] == pytest.approx(1.0)
    assert risk_rows["CCC.SZ"]["risk_weight"] == pytest.approx(0.75)
    assert stable["risk_downweighted_symbol_count"] == 2
    assert stable["downweighted_effective_candidate_count"] == pytest.approx(2.25)

    weighted_expected = (
        float(risk_rows["AAA.SZ"]["future_return_5d_after_fee"]) * 0.5
        + float(risk_rows["BBB.SZ"]["future_return_5d_after_fee"]) * 1.0
        + float(risk_rows["CCC.SZ"]["future_return_5d_after_fee"]) * 0.75
    ) / 2.25
    assert stable["downweighted_future_return_5d_mean"] == pytest.approx(weighted_expected)
    assert out["summary"]["downweighted_future_return_5d_mean"] == pytest.approx(weighted_expected)
    assert float(out["summary"]["delta_downweighted_vs_baseline_future_return_5d_mean"] or 0.0) > 0.0


def test_generate_distribution_s_track_selector_compare_respects_explicit_watch_list(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of))

    for trade_date in ("2026-05-28", "2026-05-29", "2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04", "2026-06-05"):
        _write_stock_daily_csv(
            tmp_path,
            trade_date,
            [
                f"{trade_date},AAA.SZ,10,10.1,9.9,10,0,1,1",
                f"{trade_date},BBB.SZ,10,10.1,9.9,10,0,1,1",
            ],
        )

    out = generate_distribution_s_track_selector_compare(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        repo_root=tmp_path,
        as_of_date=as_of,
        watch_list_symbols=["BBB.SZ"],
        write=False,
    )

    assert out["selection_scope"]["watch_list_mode"] == "explicit_watch_list"
    assert out["summary"]["baseline_candidate_count"] == 2
    assert out["summary"]["dropped_high_risk_count"] == 0
    assert out["by_trader"]["stable"]["baseline_symbols"] == ["BBB.SZ"]
    assert out["by_trader"]["trend"]["baseline_symbols"] == ["BBB.SZ"]

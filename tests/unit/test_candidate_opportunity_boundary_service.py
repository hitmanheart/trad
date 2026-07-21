"""
文件路径：tests/unit/test_candidate_opportunity_boundary_service.py
文件名：test_candidate_opportunity_boundary_service.py
文件职责：保护候选机会边界的成熟数据与费用读取边界。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.preflight.candidate_opportunity_boundary_service import (
    _evaluation_failure,
    _round_trip_cost_rate,
    generate_candidate_opportunity_boundary_report,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_round_trip_cost_rate_reads_formal_plan_metadata() -> None:
    assert _round_trip_cost_rate(
        {"plan_metadata": {"cost_model": {"commission": 0.0001, "slippage": 0.0003}}}
    ) == pytest.approx(0.0008)


def test_evaluation_failure_requires_successful_offline_evaluation() -> None:
    assert _evaluation_failure(
        {
            "execution_diagnostics": {
                "success": False,
                "reason": "composition_root_missing",
            }
        }
    ) == "composition_root_missing"
    assert _evaluation_failure({"execution_diagnostics": {"success": True}}) == ""


def test_opportunity_boundary_reports_not_mature_without_writing_research_plans(tmp_path: Path) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        (raw_daily_dir / f"{day}_stock_daily.csv").parent.mkdir(parents=True, exist_ok=True)
        (raw_daily_dir / f"{day}_stock_daily.csv").write_text("symbol,open\nS1,10\n", encoding="utf-8")
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "candidate_history" / "2026-01-02_candidate_symbols_by_trader.json",
        {"candidate_scores_by_trader": {"trend": [{"symbol": "S1", "score": 1.0}]}},
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {"plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}}},
    )
    output_root = tmp_path / "research"

    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=runtime_root,
        unified_root=tmp_path / "unified",
        output_root=output_root,
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        holding_days=5,
        min_signal_days=1,
    )

    assert report["status"] == "insufficient_mature_signal_days"
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["signal_days_eligible"] == 0
    assert coverage["not_mature_days"] == ["2026-01-02"]
    assert not output_root.exists()


def test_opportunity_boundary_accepts_frozen_selector_snapshot_without_legacy_history(tmp_path: Path) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        (raw_daily_dir / f"{day}_stock_daily.csv").parent.mkdir(parents=True, exist_ok=True)
        (raw_daily_dir / f"{day}_stock_daily.csv").write_text("symbol,open\nS1,10\n", encoding="utf-8")
    snapshot_root = tmp_path / "frozen_selector_snapshots"
    _write_json(
        snapshot_root / "2026-01-02_stock_selection_by_trader.json",
        {
            "stock_selector_version_id": "selector_current_test",
            "stock_selection_by_trader": {"trend": {"selected_symbols": ["S1"]}},
        },
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {"plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}}},
    )

    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=tmp_path / "runtime_data",
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        holding_days=5,
        min_signal_days=1,
        candidate_snapshot_root=snapshot_root,
    )

    assert report["status"] == "insufficient_mature_signal_days"
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["missing_candidate_days"] == []
    assert coverage["not_mature_days"] == ["2026-01-02"]
    inputs = report["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["candidate_source_kind"] == "frozen_selector_snapshot"
    assert inputs["candidate_symbol_semantics"] == "stock_selection_by_trader.<trader>.selected_symbols"

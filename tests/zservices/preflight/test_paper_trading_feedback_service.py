"""
文件路径：tests/zservices/preflight/test_paper_trading_feedback_service.py
文件名：test_paper_trading_feedback_service.py
文件职责：覆盖 paper_trading_feedback 的最小语义（facts-only、小型 SSOT、缺失/解析）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

import pytest

from zservices.preflight import paper_trading_feedback_service


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_paper_trading_feedback_keeps_typed_payload_boundaries() -> None:
    report_hints = get_type_hints(paper_trading_feedback_service.generate_paper_trading_feedback_report)
    config_hints = get_type_hints(paper_trading_feedback_service.load_paper_feedback_gate_config)
    assert report_hints["return"] is paper_trading_feedback_service.PaperTradingFeedbackPayload
    assert config_hints["return"] is paper_trading_feedback_service.PaperFeedbackGateConfig


def _write_final_only_plan(root: Path, as_of_date: str) -> None:
    _write_json(
        root / "reports" / "trader_plans" / as_of_date / "trading_plan_final.json",
        {
            "window_end": as_of_date,
            "plan_metadata": {"as_of_date": as_of_date},
        },
    )


def test_paper_trading_feedback_missing_is_not_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight.paper_trading_feedback_service import (
        OUT_LAST_DEFAULT,
        generate_paper_trading_feedback_report,
    )

    monkeypatch.chdir(tmp_path)
    out = generate_paper_trading_feedback_report(write=True)
    assert out["facts_only"] is True
    assert out["status"] == "missing"
    assert Path(OUT_LAST_DEFAULT).exists()


def test_paper_trading_feedback_ok_extracts_small_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight.paper_trading_feedback_service import generate_paper_trading_feedback_report

    monkeypatch.chdir(tmp_path)
    paper_last = tmp_path / "runtime_data" / "paper_trading_last.json"
    _write_json(
        paper_last,
        {
            "run_id": "deadbeef",
            "generated_at": "2026-02-02T00:00:00Z",
            "status": "ok",
            "reasons": [],
            "window_start": "2026-01-01",
            "window_end": "2026-01-10",
            "epoch": {"reset_day": "2026-01-01"},
            "plan_coverage_ratio": 1.0,
            "plan_days_expected": 10,
            "plan_days_present": 10,
            "plan_missing_days_count": 0,
            "universe_size": 3,
            "result": {
                "metrics_basic": {
                    "success": True,
                    "total_return": 0.12,
                    "sharpe_ratio": 1.1,
                    "max_drawdown": -0.05,
                },
                "metrics_periodic": {
                    "weekly": {"latest_period_return": 0.01, "wow_return_delta": 0.002},
                    "monthly": {"latest_period_return": 0.02, "mom_return_delta": 0.003, "yoy_return_delta": None},
                },
                "portfolio_history": [{"date": "2026-01-01"}, {"date": "2026-01-10"}],
            },
        },
    )

    out = generate_paper_trading_feedback_report(write=False)
    assert out["status"] == "ok"
    assert out["paper"]["window_end"] == "2026-01-10"
    assert out["metrics_basic"]["success"] is True
    assert out["summary"]["portfolio_days"] == 1
    assert out["summary"]["min_portfolio_days"] == 20
    assert out["summary"]["portfolio_days_remaining"] == 19
    assert out["summary"]["portfolio_days_ready"] is False
    assert out["summary"]["blocker_source"] == "account_epoch_reset_at:2026-01-01"
    assert out["paper"]["epoch_reset_day"] == "2026-01-01"
    assert "weekly_series" not in str(out)  # ensure we didn't copy the large series


def test_paper_trading_feedback_partial_data_is_treated_as_ok(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight.paper_trading_feedback_service import generate_paper_trading_feedback_report

    monkeypatch.chdir(tmp_path)
    paper_last = tmp_path / "runtime_data" / "paper_trading_last.json"
    _write_json(
        paper_last,
        {
            "run_id": "deadbeef",
            "generated_at": "2026-02-02T00:00:00Z",
            "status": "partial_data",
            "reasons": [],
            "window_start": "2026-01-01",
            "window_end": "2026-01-10",
            "plan_coverage_ratio": 1.0,
            "plan_days_expected": 10,
            "plan_days_present": 10,
            "plan_missing_days_count": 0,
            "universe_size": 3,
            "result": {
                "metrics_basic": {"success": True, "total_return": 0.12, "max_drawdown": -0.05},
                "portfolio_history": [{"date": "2026-01-01"}, {"date": "2026-01-10"}],
            },
        },
    )

    out = generate_paper_trading_feedback_report(write=False)
    assert out["status"] == "ok"
    assert "warnings" in out


def test_paper_trading_feedback_epoch_reset_cold_start_partial_data_stays_no_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight.paper_trading_feedback_service import generate_paper_trading_feedback_report

    monkeypatch.chdir(tmp_path)
    paper_last = tmp_path / "runtime_data" / "paper_trading_last.json"
    _write_json(
        paper_last,
        {
            "run_id": "cold_start",
            "generated_at": "2026-04-17T00:00:00Z",
            "status": "partial_data",
            "reasons": ["paper_window_too_short_after_epoch_reset"],
            "window_start": "2026-04-17",
            "window_end": "2026-04-17",
            "plan_coverage_ratio": 1.0,
            "plan_days_expected": 1,
            "plan_days_present": 1,
            "plan_missing_days_count": 0,
            "universe_size": 3,
            "result": {
                "replay_available": False,
                "metrics_basic": {
                    "success": False,
                    "reason": "paper_window_too_short_after_epoch_reset",
                },
                "portfolio_history": [
                    {
                        "date": "2026-04-17",
                        "cash": 200000.0,
                        "portfolio_value": 200000.0,
                        "positions": {},
                    }
                ],
            },
        },
    )

    out = generate_paper_trading_feedback_report(write=False)

    assert out["status"] == "no_data"
    assert out["reason"] == "paper_window_too_short_after_epoch_reset"
    assert out["metrics_basic"]["success"] is False


def test_paper_trading_feedback_recent_plan_coverage_accepts_final_only_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight.paper_trading_feedback_service import generate_paper_trading_feedback_report

    class _StubCalendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return type("TradingDaysResult", (), {"trading_days": ["2026-01-09", "2026-01-10"]})()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _StubCalendar(),
    )
    _write_final_only_plan(tmp_path, "2026-01-10")
    _write_json(
        tmp_path / "runtime_data" / "paper_trading_last.json",
        {
            "run_id": "deadbeef",
            "generated_at": "2026-02-02T00:00:00Z",
            "status": "ok",
            "window_start": "2026-01-01",
            "window_end": "2026-01-10",
            "inputs": {"plan_root": "reports/trader_plans"},
            "result": {
                "metrics_basic": {"success": True, "total_return": 0.12, "max_drawdown": -0.05},
                "portfolio_history": [{"date": "2026-01-01"}, {"date": "2026-01-10"}],
            },
        },
    )

    out = generate_paper_trading_feedback_report(write=False)

    summary = out.get("summary")
    assert isinstance(summary, dict)
    assert summary["plan_days_present_recent_60d"] == 1
    assert summary["plan_missing_days_count_recent_60d"] == 1

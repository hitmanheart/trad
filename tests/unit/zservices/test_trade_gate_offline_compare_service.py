"""Regression: TradeGate offline compare should be robust and replayable.

Guarantees:
- The default report only accepts exact workflow_id joins; date/prefix joins are explicit diagnostics.
- The function writes SSOT report (OUT_LAST) when `write=True`.
- Single-day evidence windows still produce a usable evaluation window.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pandas as pd
import pytest

from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType


class _EvaluationConfig(Protocol):
    evaluator_type: EvaluatorType
    evaluation_mode: EvaluationMode
    symbol: str | None
    start_date: str | None
    end_date: str | None


class _EvaluationRequest(Protocol):
    config: _EvaluationConfig


@dataclass(frozen=True)
class _FakeCalendarResult:
    trading_days: list[str]
    source: str


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def _require_number(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def test_compute_basic_metrics_marks_single_return_risk_metrics_unavailable() -> None:
    from zservices.trading.trade_gate_offline_compare_service import compute_basic_metrics

    report = compute_basic_metrics(
        {
            "portfolio_history": [
                {"portfolio_value": 100.0},
                {"portfolio_value": 110.0},
            ],
            "trade_history": [],
        }
    )

    assert report["success"] is True
    assert report["total_return"] == pytest.approx(0.1)
    assert report["volatility"] is None
    assert report["sharpe_ratio"] is None
    json.dumps(report, allow_nan=False)

    multi_observation = compute_basic_metrics(
        {
            "portfolio_history": [
                {"portfolio_value": 100.0},
                {"portfolio_value": 110.0},
                {"portfolio_value": 99.0},
            ],
            "trade_history": [],
        }
    )
    assert isinstance(multi_observation["volatility"], float)
    assert isinstance(multi_observation["sharpe_ratio"], float)
    json.dumps(multi_observation, allow_nan=False)


class _FakeEngine:
    def evaluate(self, req: _EvaluationRequest) -> object:
        # Minimal EvaluationResponse payload for compute_basic_metrics() and raw facts extraction.
        from share.contracts.evaluation_contracts import EvaluationResponse, EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        _ = req
        pm = PerformanceMetrics(
            # Contract says +1%, even if portfolio history implies something else.
            total_return=0.01,
            sharpe_ratio=0.0,
            volatility=0.0,
            max_drawdown=0.0,
            total_trades=1,
        )
        res = EvaluationResult(
            evaluator_type=req.config.evaluator_type,
            evaluation_mode=req.config.evaluation_mode,
            symbol=str(req.config.symbol or ""),
            start_date=str(req.config.start_date or ""),
            end_date=str(req.config.end_date or ""),
            success=True,
            performance_metrics=pm,
            portfolio_history=[
                {"portfolio_value": 100000.0},
                # If compute_basic_metrics mistakenly re-derives from portfolio, it would output +50%.
                {"portfolio_value": 150000.0},
            ],
            trade_history=[{"symbol": "000001.SZ", "action": "buy"}],
            metadata={
                "engine_facts": {
                    "start_date": "2026-01-08",
                    "end_date": "2026-01-08",
                    "universe": ["000001.SZ"],
                    "daily_returns": [0.01],
                }
            },
        )
        return EvaluationResponse(result=res)


class _FakeCal:
    def get_trading_days(self, *, start_date: str, end_date: str) -> _FakeCalendarResult:
        _ = start_date
        # Deterministic "trading days" list ending at end_date.
        days = [
            "2025-12-24",
            "2025-12-25",
            "2025-12-26",
            "2025-12-29",
            "2025-12-30",
            "2025-12-31",
            "2026-01-02",
            "2026-01-05",
            "2026-01-06",
            "2026-01-07",
            "2026-01-08",
        ]
        if end_date not in days:
            days.append(str(end_date))
        return _FakeCalendarResult(trading_days=days, source="fake")


def _write_post_signal_history(tmp: Path, *, as_of: str, wid: str, csv_path: str) -> Path:
    payload = {
        "signals_summary": {
            "as_of_date": as_of,
            "workflow_id": wid,
            "signal_count": 1,
            "unique_symbols": 1,
            "gross_exposure": 1.0,
            "max_abs_position_size": 0.1,
            "artifacts": {
                "signals_csv_history": csv_path,
                "signals_csv": csv_path,
            },
            "governance": {},
        }
    }
    out = tmp / f"{as_of}_{wid}_trade_gate_post_signal.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def _write_pre_exec_history(tmp: Path, *, as_of: str, wid: str) -> Path:
    payload = {
        "trade_gate_pre_execution": {
            "trade_enabled": True,
            "decision": "PASS",
            "reason": "preview",
            "evidence": {
                "as_of_date": as_of,
                "workflow_id": wid,
                "recommendation": {
                    "recommended_trade_enabled": True,
                    "recommended_decision": "PASS",
                },
            },
            "gate_version_id": "gate_v1_preview",
        }
    }
    out = tmp / f"{as_of}_{wid}_trade_gate_pre_execution.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def test_trade_gate_offline_compare_uses_exact_workflow_join_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trade_gate_offline_compare_service as m

    # Patch output locations into tmp.
    monkeypatch.setattr(m, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "trade_gate_offline_compare_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "trade_gate_offline_compare_history")
    monkeypatch.setattr(m, "A_POST_SIGNAL_HISTORY_DIR", tmp_path / "a_post_hist")
    monkeypatch.setattr(m, "B_PRE_EXEC_HISTORY_DIR", tmp_path / "b_pre_hist")
    monkeypatch.setattr(m, "UnifiedTrainingEvaluator", lambda: _FakeEngine())
    monkeypatch.setattr(m, "get_calendar_service", lambda: _FakeCal())

    m.A_POST_SIGNAL_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    m.B_PRE_EXEC_HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    # Create two post-signal records for the same date and prefix. The report
    # must use the exact workflow_id pair and ignore the later prefix match.
    as_of = "2026-01-08"
    pre_wid = "daily_workflow_20260108_164313"
    post_exact = "daily_workflow_20260108_164313"
    post_latest = "daily_workflow_20260108_173000"

    ok_csv = tmp_path / "ok.csv"
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "position_size": 0.1,
                "signal_strength": 1.0,
                "analysis_date": as_of,
            }
        ]
    ).to_csv(ok_csv, index=False)

    _write_post_signal_history(m.A_POST_SIGNAL_HISTORY_DIR, as_of=as_of, wid=post_exact, csv_path=str(ok_csv))
    _write_post_signal_history(m.A_POST_SIGNAL_HISTORY_DIR, as_of=as_of, wid=post_latest, csv_path=str(ok_csv))
    _write_pre_exec_history(m.B_PRE_EXEC_HISTORY_DIR, as_of=as_of, wid=pre_wid)

    report = m.generate_trade_gate_offline_compare_report(
        window_mode="trading_days",
        window_days=10,
        write=True,
    )

    assert Path(m.OUT_LAST).exists()

    inputs = _require_mapping(report["inputs"])
    joined_days = _require_mapping_rows(inputs["joined_days"])
    assert joined_days
    joined = joined_days[0]
    assert joined.get("join_mode") == "exact"
    assert joined.get("post_workflow_id") is None

    ew = _require_mapping(report["evaluation_window"])
    assert ew.get("end_date") == as_of
    assert _require_mapping(ew["meta"]).get("adjusted") is True

    # Convergence-2: evidence metrics must prefer PerformanceMetrics over portfolio re-derivation.
    baseline = _require_mapping(report["baseline"])
    base_metrics = _require_mapping(baseline["metrics"])
    assert abs(_require_number(base_metrics["total_return"]) - 0.01) < 1e-12
    usage_contract = _require_mapping(report["usage_contract"])
    assert usage_contract.get("result_usage_scope") == "historical_attribution_only"
    assert (
        usage_contract.get("current_promote_guidance") == "not_valid_for_current_promote_without_formal_current_pair"
    )

"""Regression: TradeGate offline compare should be robust and replayable.

Guarantees:
- If exact join days have empty signals but a prefix-latest join has signals, the report selects that join.
- The function writes SSOT report (OUT_LAST) when `write=True`.
- Single-day evidence windows still produce a usable evaluation window.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


class _FakeEngine:
    def evaluate(self, req):  # noqa: ANN001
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
    def get_trading_days(self, *, start_date: str, end_date: str):  # noqa: ANN001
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
        return type("CalResult", (), {"trading_days": days, "source": "fake"})()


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


def test_trade_gate_offline_compare_prefers_prefix_latest_with_signals(tmp_path, monkeypatch) -> None:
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

    # Create two post-signal records for the same date and prefix:
    # - exact match workflow has empty signals
    # - prefix-latest workflow has 1 signal
    as_of = "2026-01-08"
    pre_wid = "daily_workflow_20260108_164313"
    post_exact = "daily_workflow_20260108_164313"
    post_latest = "daily_workflow_20260108_173000"

    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text(
        "symbol,position_size,signal_strength,analysis_date\n",
        encoding="utf-8",
    )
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

    _write_post_signal_history(m.A_POST_SIGNAL_HISTORY_DIR, as_of=as_of, wid=post_exact, csv_path=str(empty_csv))
    _write_post_signal_history(m.A_POST_SIGNAL_HISTORY_DIR, as_of=as_of, wid=post_latest, csv_path=str(ok_csv))
    _write_pre_exec_history(m.B_PRE_EXEC_HISTORY_DIR, as_of=as_of, wid=pre_wid)

    report = m.generate_trade_gate_offline_compare_report(
        window_mode="trading_days",
        window_days=10,
        write=True,
    )

    assert Path(m.OUT_LAST).exists()

    assert report.get("inputs", {}).get("joined_days")
    joined = report["inputs"]["joined_days"][0]
    assert joined.get("join_mode") == "prefix_latest"
    assert joined.get("post_workflow_id") == post_latest

    ew = report.get("evaluation_window") or {}
    assert ew.get("end_date") == as_of
    assert (ew.get("meta") or {}).get("adjusted") is True

    # Convergence-2: evidence metrics must prefer PerformanceMetrics over portfolio re-derivation.
    base_metrics = (report.get("baseline") or {}).get("metrics") or {}
    assert abs(float(base_metrics.get("total_return") or 0.0) - 0.01) < 1e-12
    assert (report.get("usage_contract") or {}).get("result_usage_scope") == "historical_attribution_only"
    assert (
        (report.get("usage_contract") or {}).get("current_promote_guidance")
        == "not_valid_for_current_promote_without_formal_current_pair"
    )

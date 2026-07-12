# tests/zservices/trading/test_trading_policy_tuning_report.py
# trading_policy_tuning_report: unit tests for the facts-only tuning report generator.

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write_plan_day(plan_root: Path, day: str, payload: dict[str, Any]) -> None:
    d = plan_root / day
    d.mkdir(parents=True, exist_ok=True)
    (d / "trading_plan_final.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_generate_trading_policy_tuning_report_ok_with_mocked_backtest(tmp_path, monkeypatch) -> None:
    # Local plan SSOT sample (minimal contract).
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_plan_day(
        plan_root,
        "2026-01-01",
        {
            "signals": [{"symbol": "AAA.SZ", "target_position": 1.0}],
            "diagnostics": {"market_env": {"risk_level": "good"}},
        },
    )
    _write_plan_day(
        plan_root,
        "2026-01-02",
        {
            "signals": [{"symbol": "AAA.SZ", "target_position": 1.0}],
            "diagnostics": {"market_env": {"risk_level": "good"}},
        },
    )

    import zservices.trading.trading_plan_offline_evaluation_service as m

    # Avoid any real local-market-data reads inside the tuning report.
    monkeypatch.setattr(
        m,
        "_filter_universe_for_calendar_alignment",
        lambda *, universe, window_start, window_end, context: (list(universe), []),
    )
    monkeypatch.setattr(m, "_load_cash_events_by_date", lambda *, start_date, end_date: {})

    def _fake_run_backtest_via_unified(*_a, **_kw):
        # Minimal EvaluationResult-like object (facts-only).
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=m.EvaluatorType.BACKTEST,
            evaluation_mode=m.EvaluationMode.PAPER_TRADING,
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.10, max_drawdown=-0.05),
            portfolio_history=[],
            trade_history=[],
            metadata={"engine_facts": {"order_history": []}},
        )

    monkeypatch.setattr(m, "_run_backtest_via_unified", _fake_run_backtest_via_unified)
    monkeypatch.setattr(
        m,
        "compute_basic_metrics",
        lambda *_a, **_kw: {"success": True, "total_return": 0.10, "max_drawdown": -0.05},
    )
    monkeypatch.setattr(m, "_extract_execution_diagnostics", lambda **_kw: {"cost": {"turnover": 1000.0}})
    monkeypatch.setattr(m, "_avg_nav", lambda _ph: 100000.0)

    out = m.generate_trading_policy_tuning_report(plan_root=str(plan_root), horizon_trading_days=2, write=False)
    assert out.get("status") == "ok"
    best = out.get("best")
    assert isinstance(best, dict)
    assert best.get("candidate") is not None


def test_generate_trading_policy_tuning_report_can_override_window_end(tmp_path, monkeypatch) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_plan_day(
        plan_root,
        "2026-01-01",
        {"signals": [{"symbol": "AAA.SZ", "target_position": 1.0}], "diagnostics": {"market_env": {"risk_level": "good"}}},
    )
    _write_plan_day(
        plan_root,
        "2026-01-02",
        {"signals": [{"symbol": "AAA.SZ", "target_position": 1.0}], "diagnostics": {"market_env": {"risk_level": "good"}}},
    )
    _write_plan_day(
        plan_root,
        "2026-01-03",
        {"signals": [{"symbol": "AAA.SZ", "target_position": 1.0}], "diagnostics": {"market_env": {"risk_level": "good"}}},
    )

    import zservices.trading.trading_plan_offline_evaluation_service as m

    monkeypatch.setattr(
        m,
        "_filter_universe_for_calendar_alignment",
        lambda *, universe, window_start, window_end, context: (list(universe), []),
    )
    monkeypatch.setattr(m, "_load_cash_events_by_date", lambda *, start_date, end_date: {})

    def _fake_run_backtest_via_unified(*_a, **_kw):
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=m.EvaluatorType.BACKTEST,
            evaluation_mode=m.EvaluationMode.PAPER_TRADING,
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.10, max_drawdown=-0.05),
            portfolio_history=[],
            trade_history=[],
            metadata={"engine_facts": {"order_history": []}},
        )

    monkeypatch.setattr(m, "_run_backtest_via_unified", _fake_run_backtest_via_unified)
    monkeypatch.setattr(
        m,
        "compute_basic_metrics",
        lambda *_a, **_kw: {"success": True, "total_return": 0.10, "max_drawdown": -0.05},
    )
    monkeypatch.setattr(m, "_extract_execution_diagnostics", lambda **_kw: {"cost": {"turnover": 1000.0}})
    monkeypatch.setattr(m, "_avg_nav", lambda _ph: 100000.0)

    out = m.generate_trading_policy_tuning_report(
        plan_root=str(plan_root),
        horizon_trading_days=2,
        window_end="2026-01-02",
        write=False,
    )
    assert out.get("status") == "ok"
    assert out.get("window_end") == "2026-01-02"
    raw_inputs = out.get("inputs")
    inp = raw_inputs if isinstance(raw_inputs, dict) else {}
    assert inp.get("window_end") == "2026-01-02"


def test_generate_trading_policy_tuning_report_fail_fast_too_many_dropped(tmp_path, monkeypatch) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_plan_day(
        plan_root,
        "2026-01-01",
        {
            "signals": [{"symbol": "AAA.SZ", "target_position": 1.0}],
            "diagnostics": {"market_env": {"risk_level": "good"}},
        },
    )

    import zservices.trading.trading_plan_offline_evaluation_service as m

    # 3 dropped symbols => should fail-fast (max is 2).
    monkeypatch.setattr(
        m,
        "_filter_universe_for_calendar_alignment",
        lambda *, universe, window_start, window_end, context: (
            list(universe),
            [
                {"symbol": "X1", "reason": "market_data_missing"},
                {"symbol": "X2", "reason": "market_data_missing"},
                {"symbol": "X3", "reason": "market_data_missing"},
            ],
        ),
    )

    out = m.generate_trading_policy_tuning_report(plan_root=str(plan_root), horizon_trading_days=1, write=False)
    assert out.get("status") == "error"
    assert out.get("reason") == "universe_dropped_too_many"

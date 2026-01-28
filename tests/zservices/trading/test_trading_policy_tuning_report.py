# tests/zservices/trading/test_trading_policy_tuning_report.py
# trading_policy_tuning_report: unit tests for the facts-only tuning report generator.

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write_plan_day(plan_root: Path, day: str, payload: dict[str, Any]) -> None:
    d = plan_root / day
    d.mkdir(parents=True, exist_ok=True)
    (d / "trading_plan_default.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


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

    class _StubEngine:
        def run_backtest(self, *args, **kwargs):
            # Minimal payload consumed by compute_basic_metrics / exec diagnostics
            return {"portfolio_history": [], "trade_history": [], "order_history": []}

    monkeypatch.setattr(m, "RealDailyBacktestEngine", _StubEngine)
    monkeypatch.setattr(
        m,
        "compute_basic_metrics",
        lambda *_a, **_kw: {"success": True, "total_return": 0.10, "max_drawdown": -0.05},
    )
    monkeypatch.setattr(m, "_extract_execution_diagnostics", lambda **_kw: {"cost": {"turnover": 1000.0}})
    monkeypatch.setattr(m, "_avg_nav", lambda _ph: 100000.0)

    out = m.generate_trading_policy_tuning_report(plan_root=str(plan_root), horizon_trading_days=2, write=False)
    assert out.get("status") == "ok"
    assert (out.get("best") or {}).get("candidate") is not None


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

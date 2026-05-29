from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_offline_eval_candidate_replay_keeps_zero_target_exit_semantics(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    captured: dict[str, dict[str, list[dict[str, Any]]]] = {}

    class _FakeReplaySignalsStrategy:
        def __init__(self, *, signals_by_date: dict[str, list[dict[str, Any]]], name: str) -> None:
            self.name = str(name)
            self.signals_by_date = signals_by_date
            captured[self.name] = signals_by_date

    def _fake_run_backtest_via_unified(
        *_a: object,
        config: Any,
        strategy_instance: object,
        **_kw: object,
    ) -> Any:
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 100_000.0}, {"portfolio_value": 100_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.0], "order_history": []}},
        )

    monkeypatch.setattr(svc, "ReplaySignalsStrategy", _FakeReplaySignalsStrategy)
    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_default.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.4}]},
    )
    _write_json(
        plan_root / "2026-01-03" / "trading_plan_default.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.0}]},
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["default"],
        horizons=[2],
        write=False,
        index_symbol=None,
    )

    candidate_signals = captured["TradingPlanSignals"]
    assert candidate_signals["2026-01-02"] == [{"symbol": "000001.SZ", "target_position": 0.4}]
    assert candidate_signals["2026-01-03"][0]["symbol"] == "000001.SZ"
    assert candidate_signals["2026-01-03"][0]["target_position"] == 0.0
    assert candidate_signals["2026-01-03"][0]["tag"] == "rebalance_sell_to_zero"

    row = report["results"]["default__2"]
    diag = row["candidate"]["execution_diagnostics"]
    assert diag["signals_last_day"]["nonzero_count"] == 0
    assert diag["signals_last_day"]["sum_target_position"] == 0.0

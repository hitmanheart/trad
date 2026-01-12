from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_trading_plan_offline_eval_report_smoke(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    # Make the calendar fail to force directory-day fallback.
    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    class _FakeEngine:
        def run_backtest(self, cfg, strategy_instance):  # type: ignore[no-untyped-def]
            name = getattr(strategy_instance, "name", "")
            if name == "CashBaseline":
                values = [100_000.0, 100_000.0]
            elif name == "EqualWeightBaseline":
                values = [100_000.0, 110_000.0]
            elif name == "TradingPlanSignalsGoverned":
                values = [100_000.0, 115_000.0]
            else:
                values = [100_000.0, 120_000.0]
            return {
                "start_date": cfg.start_date,
                "end_date": cfg.end_date,
                "portfolio_history": [{"portfolio_value": v} for v in values],
                "trade_history": [],
            }

    monkeypatch.setattr(svc, "RealDailyBacktestEngine", _FakeEngine)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
    )
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_governed_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.4}]},
    )
    # Create a later day directory without trader plan file (missing day is tolerated and recorded),
    # but with a default plan carrying cost_model metadata (SSOT) to verify cost model reuse.
    _write_json(
        plan_root / "2026-01-03" / "trading_plan_default.json",
        {"plan_metadata": {"cost_model": {"commission": 0.001, "slippage": 0.002}}},
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["stable"],
        horizons=[2],
        write=False,
        index_symbol=None,
    )

    assert report["window_end"] == "2026-01-03"
    assert report["config"]["commission"] == pytest.approx(0.001)
    assert report["config"]["slippage"] == pytest.approx(0.002)
    assert report["config"]["cost_model_source"] == "plan_metadata.cost_model"
    assert report["config"]["execution_snapshot"]["engine"] == "real_daily_backtest"
    assert report["config"]["execution_snapshot"]["venue"]["config"]["fee"]["params"]["fee_rate"] == pytest.approx(
        0.001
    )
    key = "stable__2"
    assert key in report["results"]
    row = report["results"][key]
    assert row["missing_days"] == ["2026-01-03"]

    cand = row["candidate"]["metrics"]
    assert cand["success"] is True
    assert cand["total_return"] == pytest.approx(0.2)
    diag = row["candidate"]["execution_diagnostics"]
    assert diag["facts_only"] is True
    assert diag["trade_count"] == 0
    assert diag["signals_last_day"]["nonzero_count"] == 0

    gov = row["candidate_governed"]["metrics"]
    assert gov["success"] is True
    assert gov["total_return"] == pytest.approx(0.15)

    eq = row["baselines"]["equal_weight"]["metrics"]
    assert eq["success"] is True
    assert eq["total_return"] == pytest.approx(0.1)

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pandas as pd
import pytest


class _DummyCalendarService:
    def __init__(self, trading_days: list[str]) -> None:
        self._trading_days = list(trading_days)

    def is_trading_day(self, day: str) -> bool:
        return str(day) in set(self._trading_days)

    def get_trading_days(self, *, start_date: str, end_date: str) -> SimpleNamespace:
        days = [d for d in self._trading_days if str(start_date) <= d <= str(end_date)]
        return SimpleNamespace(source="unit_test", cache_hit=True, error_message="", trading_days=days)


def _write_plan(*, path: Path, symbols: list[str]) -> None:
    # Minimal plan artifact: offline eval service extracts `signals` list.
    payload = {
        "signals": [{"symbol": s, "target_position": 0.1} for s in symbols],
        "trading_plan": {"orders": [], "total_value": 0.0, "status": "success"},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_offline_eval_filters_missing_bar_symbol_to_avoid_full_window_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: one suspended/missing-bar symbol must not invalidate the whole window."""
    import backtest.engine.real_daily_backtest as engine_mod
    import zservices.preflight.data_readiness_service as preflight
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    # Use an explicit unit-test calendar instead of depending on real calendar SSOT.
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: _DummyCalendarService(["2026-01-01", "2026-01-02", "2026-01-03"]),
    )

    # Deterministic "trading days" for the engine.
    monkeypatch.setattr(
        engine_mod,
        "ensure_trading_calendar_ready",
        lambda *, start_date, end_date, context: ["2026-01-01", "2026-01-02", "2026-01-03"],
    )
    monkeypatch.setattr(
        preflight,
        "ensure_trading_calendar_ready",
        lambda *, start_date, end_date, context: ["2026-01-01", "2026-01-02", "2026-01-03"],
    )

    class _DM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (start_date, end_date, with_indicators)
            idx = pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"])
            if symbol == "B":
                # Missing the last trading day -> should be filtered out.
                idx = pd.to_datetime(["2026-01-01", "2026-01-02"])
            close = pd.Series([10.0 + i for i in range(len(idx))], index=idx, dtype="float64")
            df = pd.DataFrame(
                {
                    "open": close,
                    "high": close,
                    "low": close,
                    "close": close,
                    "volume": 1000.0,
                }
            )
            return df

    dm = _DM()
    # The engine's multi-asset readiness check uses preflight.ensure_market_data_ready_for_range,
    # which resolves the local-only UDM via get_local_unified_data_manager.
    monkeypatch.setattr(preflight, "get_local_unified_data_manager", lambda: dm)
    # The backtest engine also resolves local-only UDM via get_local_unified_data_manager.
    monkeypatch.setattr(engine_mod, "get_local_unified_data_manager", lambda: dm)
    # Our universe alignment filter reads directly from the persistence layer.
    import zinfra.persistence.unified_data_manager as udm_mod

    monkeypatch.setattr(udm_mod, "get_local_unified_data_manager", lambda: dm)

    # Create minimal plan_root with three days and signals containing two symbols (A, B).
    plan_root = tmp_path / "plans_root"
    for d in ["2026-01-01", "2026-01-02", "2026-01-03"]:
        day_dir = plan_root / d
        _write_plan(path=day_dir / "trading_plan_explorer.json", symbols=["A", "B"])

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[3],
        index_symbol=None,
        write=False,
    )
    results = cast(dict[str, Any], report.get("results") if isinstance(report.get("results"), dict) else {})
    result_item = results.get("explorer__3")
    item = cast(dict[str, Any], result_item if isinstance(result_item, dict) else {})

    assert float(item.get("universe_drop_ratio") or 0.0) > 0.0
    assert int(item.get("universe_dropped_count") or 0) == 1

    inputs = cast(dict[str, Any], report.get("inputs") if isinstance(report.get("inputs"), dict) else {})
    consistency = cast(
        dict[str, Any],
        inputs.get("plan_input_consistency_window_end")
        if isinstance(inputs.get("plan_input_consistency_window_end"), dict)
        else {},
    )
    assert consistency.get("stale_traders") == ["explorer"]
    by_trader = cast(
        dict[str, Any],
        consistency.get("by_trader") if isinstance(consistency.get("by_trader"), dict) else {},
    )
    assert "default" not in by_trader

    cand = cast(dict[str, Any], item.get("candidate") if isinstance(item.get("candidate"), dict) else {})
    cm = cast(dict[str, Any], cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {})
    assert cm.get("success") is True

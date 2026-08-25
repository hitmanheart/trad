"""
文件路径：tests/unit/zservices/test_trading_plan_generation_auto_exclusions.py
文件名：test_trading_plan_generation_auto_exclusions.py
文件职责：保护交易计划 auto-exclusions 的本地数据剔除语义。
"""

from __future__ import annotations

import pandas as pd
import pytest

from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
from zservices.trading.trading_plan_generation_service_modules import (
    trading_plan_generation_service_auto_exclusions as mod,
)


def _cfg() -> TradingPlanGenerationConfig:
    return TradingPlanGenerationConfig(
        enable_local_market_data_preflight=False,
        max_candidate_eval_per_trader=10,
        offline_eval_horizon=5,
        candidate_ohlcv_lookback_days=180,
        local_market_data_max_insufficient_history_symbols=0,
        local_market_data_max_behind_symbols=0,
    )


class _DataManager:
    def __init__(self, frames: dict[str, pd.DataFrame]) -> None:
        self.frames = frames

    def get_stock_data(self, *, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        return self.frames.get(symbol, pd.DataFrame())


def test_auto_exclusions_snapshot_skips_when_data_manager_missing() -> None:
    excluded, diag = mod._compute_auto_exclusions_for_snapshot(
        snapshot={"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"]}}},
        as_of_date="2026-01-08",
        cfg=_cfg(),
        data_manager=None,
    )

    assert excluded == set()
    assert diag["status"] == "skipped"
    assert diag["reason"] == "data_manager_missing"


def test_auto_exclusions_snapshot_skips_empty_snapshot() -> None:
    excluded, diag = mod._compute_auto_exclusions_for_snapshot(
        snapshot={},
        as_of_date="2026-01-08",
        cfg=_cfg(),
        data_manager=_DataManager({}),
    )

    assert excluded == set()
    assert diag["status"] == "skipped"
    assert diag["reason"] == "empty_snapshot"


def test_auto_exclusions_snapshot_excludes_non_tradable_zero_volume() -> None:
    data_manager = _DataManager(
        {
            "000001.SZ": pd.DataFrame([{"volume": 100.0}]),
            "000002.SZ": pd.DataFrame([{"volume": 0.0}]),
        }
    )

    excluded, diag = mod._compute_auto_exclusions_for_snapshot(
        snapshot={
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["000001.SZ", "000002.SZ"]},
            }
        },
        as_of_date="2026-01-08",
        cfg=_cfg(),
        data_manager=data_manager,
    )

    assert excluded == {"000002.SZ"}
    assert diag["status"] == "success"
    assert diag["candidate_symbols_checked"] == 2
    assert diag["excluded_not_tradable_as_of"] == 1
    assert diag["excluded_preview"] == ["000002.SZ"]


def test_auto_exclusions_symbol_list_preserves_context_and_missing_bar_exclusion() -> None:
    excluded, diag = mod._compute_auto_exclusions_for_symbol_list(
        symbols=["000001.SZ", "000002.SZ"],
        as_of_date="2026-01-08",
        cfg=_cfg(),
        data_manager=_DataManager({"000001.SZ": pd.DataFrame([{"volume": 100.0}])}),
        context={"source": "unit"},
    )

    assert excluded == {"000002.SZ"}
    assert diag["status"] == "success"
    assert diag["symbols_checked"] == 2
    assert diag["excluded_not_tradable_as_of"] == 1
    assert diag["context"] == {"source": "unit"}


def test_auto_exclusions_snapshot_keeps_generic_preflight_no_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    def _fake_preflight(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {
            "status": "success",
            "excluded_symbols_insufficient_history": [],
            "excluded_symbols_behind": [],
        }

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        _fake_preflight,
    )
    cfg = TradingPlanGenerationConfig(
        enable_local_market_data_preflight=True,
        max_candidate_eval_per_trader=10,
        offline_eval_horizon=5,
        candidate_ohlcv_lookback_days=180,
        local_market_data_max_insufficient_history_symbols=0,
        local_market_data_max_behind_symbols=0,
    )

    excluded, diag = mod._compute_auto_exclusions_for_snapshot(
        snapshot={"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"]}}},
        as_of_date="2026-01-08",
        cfg=cfg,
        data_manager=_DataManager({"000001.SZ": pd.DataFrame([{"volume": 100.0}])}),
    )

    assert excluded == set()
    assert diag["status"] == "success"
    assert calls[0]["write_report"] is False


def test_auto_exclusions_symbol_list_keeps_generic_preflight_no_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    def _fake_preflight(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {
            "status": "success",
            "excluded_symbols_insufficient_history": [],
            "excluded_symbols_behind": [],
        }

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        _fake_preflight,
    )
    cfg = TradingPlanGenerationConfig(
        enable_local_market_data_preflight=True,
        max_candidate_eval_per_trader=10,
        offline_eval_horizon=5,
        candidate_ohlcv_lookback_days=180,
        local_market_data_max_insufficient_history_symbols=0,
        local_market_data_max_behind_symbols=0,
    )

    excluded, diag = mod._compute_auto_exclusions_for_symbol_list(
        symbols=["000001.SZ"],
        as_of_date="2026-01-08",
        cfg=cfg,
        data_manager=_DataManager({"000001.SZ": pd.DataFrame([{"volume": 100.0}])}),
        context=None,
    )

    assert excluded == set()
    assert diag["status"] == "success"
    assert calls[0]["write_report"] is False

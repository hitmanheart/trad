# tests/unit/strategies/test_stock_selector_explorer.py
#
# Purpose: ensure explorer trader_type produces a real, replayable selection output (no empty/unknown type).

"""
文件路径：tests/unit/strategies/test_stock_selector_explorer.py
文件名：test_stock_selector_explorer.py
主要功能/职责：验证 explorer 交易员类型在 Layer-2 选股中能稳定产出结果（不返回空、不依赖随机/假数据兜底）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import pandas as pd

from strategies.stock_selector import StockSelector
from zservices.trading.stock_selection_service import (
    build_stock_selection_request,
    run_stock_selection,
)


@dataclass(frozen=True)
class _DummyDataManager:
    by_symbol: dict[str, pd.DataFrame]

    def get_stock_data(  # noqa: D401
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        **kwargs: Any,
    ) -> pd.DataFrame:
        _ = start_date
        _ = end_date
        _ = kwargs
        return self.by_symbol.get(str(symbol), pd.DataFrame()).copy()


def _make_ohlcv(symbol: str, *, start: date, days: int, volume: float) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    price = 10.0
    for i in range(days):
        d = start + timedelta(days=i)
        price = price * 1.001
        rows.append({"symbol": symbol, "date": d.isoformat(), "close": price, "volume": volume})
    return pd.DataFrame(rows)


def test_explorer_returns_non_empty_and_diagnostics(monkeypatch) -> None:
    as_of_date = "2025-01-10"

    start = date(2024, 10, 1)
    df_a = _make_ohlcv("000001.SZ", start=start, days=120, volume=1000.0)
    df_b = _make_ohlcv("000002.SZ", start=start, days=120, volume=500.0)
    df_c = _make_ohlcv("000003.SZ", start=start, days=120, volume=10.0)
    mgr = _DummyDataManager({"000001.SZ": df_a, "000002.SZ": df_b, "000003.SZ": df_c})

    selector = StockSelector(
        {
            "supervised_enabled": False,
            "explorer_min_score": 0.0,
            "explorer_candidate_limit": 200,
            "explorer_top_n": 50,
        },
        data_manager=mgr,
    )

    score_map = {"000001.SZ": 80.0, "000002.SZ": 70.0, "000003.SZ": 60.0}

    def _fake_fundamental_filter(  # noqa: D401
        self: StockSelector,
        symbol: str,
        *,
        min_score: float,
        min_rating: str,
        trace_id: str,
    ) -> dict[str, Any] | None:
        _ = min_score
        _ = min_rating
        _ = trace_id
        return {"comprehensive_score": float(score_map.get(str(symbol), 0.0))}

    def _fake_basic_ti(self: StockSelector, symbol: str) -> dict[str, Any]:
        # 仅用确定性输出；给 000002.SZ 一点技术加分，验证“技术轻量加减分”路径生效
        if str(symbol) == "000002.SZ":
            return {"rsi": 55.0, "macd_signal": 1.0, "ma_trend": "up"}
        return {"rsi": 55.0, "macd_signal": 0.0, "ma_trend": "neutral"}

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _fake_fundamental_filter)
    monkeypatch.setattr(StockSelector, "_get_basic_technical_indicators", _fake_basic_ti)

    req = build_stock_selection_request(
        trader_type="explorer",
        as_of_date=as_of_date,
        universe=["000001.SZ", "000002.SZ", "000003.SZ"],
        trace_id="t",
    )

    md = {
        "000001.SZ": df_a[df_a["date"] == as_of_date].copy(),
        "000002.SZ": df_b[df_b["date"] == as_of_date].copy(),
        "000003.SZ": df_c[df_c["date"] == as_of_date].copy(),
    }
    res = run_stock_selection(selector, req, md)

    assert res.selected_symbols
    assert (res.diagnostics or {}).get("mode") == "explorer"
    assert len(res.scores) == len(res.selected_symbols)


def test_explorer_returns_empty_when_fundamental_missing_and_no_repair_signal(monkeypatch) -> None:
    as_of_date = "2025-01-10"

    start = date(2024, 10, 1)
    df_a = _make_ohlcv("000001.SZ", start=start, days=120, volume=10.0)
    df_b = _make_ohlcv("000002.SZ", start=start, days=120, volume=999.0)
    mgr = _DummyDataManager({"000001.SZ": df_a, "000002.SZ": df_b})

    selector = StockSelector(
        {
            "supervised_enabled": False,
            "explorer_min_score": 80.0,  # 刻意提高阈值，触发“基本面为空”的降级
            "explorer_top_n": 50,
        },
        data_manager=mgr,
    )

    def _always_none(  # noqa: D401
        self: StockSelector,
        symbol: str,
        *,
        min_score: float,
        min_rating: str,
        trace_id: str,
    ) -> dict[str, Any] | None:
        _ = self
        _ = symbol
        _ = min_score
        _ = min_rating
        _ = trace_id
        return None

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _always_none)
    monkeypatch.setattr(
        StockSelector,
        "_get_basic_technical_indicators",
        lambda self, symbol: {"rsi": 20.0, "macd_signal": -1.0, "ma_trend": "down"},
    )

    req = build_stock_selection_request(
        trader_type="explorer",
        as_of_date=as_of_date,
        universe=["000001.SZ", "000002.SZ"],
        trace_id="t",
    )

    md = {
        "000001.SZ": df_a[df_a["date"] == as_of_date].copy(),
        "000002.SZ": df_b[df_b["date"] == as_of_date].copy(),
    }
    res = run_stock_selection(selector, req, md)

    assert res.selected_symbols == []
    assert (res.diagnostics or {}).get("mode") == "explorer"
    assert (res.diagnostics or {}).get("selection_kind") == "no_structural_repair_candidate"
    assert (res.diagnostics or {}).get("selected_count") == 0
    assert res.scores == []


def test_explorer_soft_fundamental_entry_prefers_repair_like_symbols_before_fallback(monkeypatch) -> None:
    as_of_date = "2025-01-10"

    start = date(2024, 10, 1)
    df_a = _make_ohlcv("000001.SZ", start=start, days=120, volume=100.0)
    df_b = _make_ohlcv("000002.SZ", start=start, days=120, volume=900.0)
    mgr = _DummyDataManager({"000001.SZ": df_a, "000002.SZ": df_b})

    selector = StockSelector(
        {
            "supervised_enabled": False,
            "explorer_min_score": 80.0,
            "explorer_top_n": 50,
        },
        data_manager=mgr,
    )

    def _always_none(  # noqa: D401
        self: StockSelector,
        symbol: str,
        *,
        min_score: float,
        min_rating: str,
        trace_id: str,
    ) -> dict[str, Any] | None:
        _ = self
        _ = symbol
        _ = min_score
        _ = min_rating
        _ = trace_id
        return None

    def _repair_like_ti(self: StockSelector, symbol: str) -> dict[str, Any]:
        _ = self
        if str(symbol) == "000001.SZ":
            return {"rsi": 55.0, "macd_signal": 1.0, "ma_trend": "up"}
        return {"rsi": 20.0, "macd_signal": -1.0, "ma_trend": "down"}

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _always_none)
    monkeypatch.setattr(StockSelector, "_get_basic_technical_indicators", _repair_like_ti)

    req = build_stock_selection_request(
        trader_type="explorer",
        as_of_date=as_of_date,
        universe=["000001.SZ", "000002.SZ"],
        trace_id="t",
    )

    md = {
        "000001.SZ": df_a[df_a["date"] == as_of_date].copy(),
        "000002.SZ": df_b[df_b["date"] == as_of_date].copy(),
    }
    res = run_stock_selection(selector, req, md)

    assert res.selected_symbols
    assert (res.diagnostics or {}).get("selection_kind") == "structural_repair_fundamental_then_light_technical"
    assert res.selected_symbols[0] == "000001.SZ"


def test_explorer_default_top_n_aligns_with_formal_200_20_contract(monkeypatch) -> None:
    as_of_date = "2025-01-10"
    start = date(2024, 10, 1)

    symbols = [f"{i:06d}.SZ" for i in range(1, 26)]
    by_symbol = {sym: _make_ohlcv(sym, start=start, days=120, volume=1000.0 + idx) for idx, sym in enumerate(symbols)}
    mgr = _DummyDataManager(by_symbol)

    selector = StockSelector(
        {
            "supervised_enabled": False,
            "explorer_min_score": 0.0,
            "explorer_candidate_limit": 200,
        },
        data_manager=mgr,
    )

    score_map = {sym: float(100 - idx) for idx, sym in enumerate(symbols)}

    def _fake_fundamental_filter(self: StockSelector, symbol: str, **kwargs: Any) -> dict[str, Any] | None:
        _ = self
        _ = kwargs
        return {"comprehensive_score": float(score_map[str(symbol)])}

    def _flat_ti(self: StockSelector, symbol: str) -> dict[str, Any]:
        _ = self
        _ = symbol
        return {"rsi": 55.0, "macd_signal": 1.0, "ma_trend": "up"}

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _fake_fundamental_filter)
    monkeypatch.setattr(StockSelector, "_get_basic_technical_indicators", _flat_ti)

    req = build_stock_selection_request(
        trader_type="explorer",
        as_of_date=as_of_date,
        universe=symbols,
        trace_id="t",
    )
    md = {sym: df[df["date"] == as_of_date].copy() for sym, df in by_symbol.items()}
    res = run_stock_selection(selector, req, md)

    assert len(res.selected_symbols) == 20
    assert (res.diagnostics or {}).get("selected_count") == 20


def test_explorer_structural_repair_penalizes_overheated_chase(monkeypatch) -> None:
    as_of_date = "2025-01-10"
    start = date(2024, 10, 1)
    df_a = _make_ohlcv("000001.SZ", start=start, days=120, volume=1000.0)
    df_b = _make_ohlcv("000002.SZ", start=start, days=120, volume=900.0)
    mgr = _DummyDataManager({"000001.SZ": df_a, "000002.SZ": df_b})

    selector = StockSelector(
        {
            "supervised_enabled": False,
            "explorer_min_score": 0.0,
            "explorer_top_n": 20,
        },
        data_manager=mgr,
    )

    def _same_fundamental(self: StockSelector, symbol: str, **kwargs: Any) -> dict[str, Any] | None:
        _ = self
        _ = symbol
        _ = kwargs
        return {"comprehensive_score": 70.0}

    def _repair_style_ti(self: StockSelector, symbol: str) -> dict[str, Any]:
        _ = self
        if str(symbol) == "000001.SZ":
            return {"rsi": 82.0, "macd_signal": 1.0, "ma_trend": "up"}
        return {"rsi": 55.0, "macd_signal": 1.0, "ma_trend": "up"}

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _same_fundamental)
    monkeypatch.setattr(StockSelector, "_get_basic_technical_indicators", _repair_style_ti)

    req = build_stock_selection_request(
        trader_type="explorer",
        as_of_date=as_of_date,
        universe=["000001.SZ", "000002.SZ"],
        trace_id="t",
    )
    md = {
        "000001.SZ": df_a[df_a["date"] == as_of_date].copy(),
        "000002.SZ": df_b[df_b["date"] == as_of_date].copy(),
    }
    res = run_stock_selection(selector, req, md)

    assert res.selected_symbols[0] == "000002.SZ"
    assert (res.diagnostics or {}).get("selection_kind") == "structural_repair_fundamental_then_light_technical"

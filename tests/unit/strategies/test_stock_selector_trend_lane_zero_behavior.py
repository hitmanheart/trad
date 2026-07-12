"""
文件路径：tests/unit/strategies/test_stock_selector_trend_lane_zero_behavior.py
文件名：test_stock_selector_trend_lane_zero_behavior.py
文件职责：为 P3-G0 提供 trend lane 的固定 fixture 零行为断言，锁定趋势筛选、技术确认与关键 diagnostics。
"""

from __future__ import annotations

from typing import cast

import pandas as pd
import pytest

from share.interfaces import IMarketEnvJudge
from strategies.stock_selector import StockSelector


class _StubMarketJudge:
    def judge_market_state(self, market_data: pd.DataFrame) -> object:
        _ = market_data

        class _Value:
            def __init__(self, value: str) -> None:
                self.value = value

        class _Result:
            environment = _Value("normal")
            confidence = 0.9
            trend_direction = _Value("up")
            volatility_state = _Value("medium")
            probability_distribution: dict[str, float] = {}

        return _Result()


def _market_judge() -> IMarketEnvJudge:
    return cast(IMarketEnvJudge, _StubMarketJudge())


def _make_market_data() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"symbol": "AAA", "open": 10.0, "close": 10.2, "volume": 1000.0},
            {"symbol": "BBB", "open": 20.0, "close": 20.5, "volume": 1200.0},
            {"symbol": "CCC", "open": 30.0, "close": 29.8, "volume": 900.0},
        ]
    ).set_index("symbol")


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_trend_lane_zero_behavior_comprehensive_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: False)
    monkeypatch.setattr(
        StockSelector,
        "_compute_local_market_features_from_snapshots",
        lambda self, symbols, as_of_yyyymmdd: pd.DataFrame(
            [
                {"symbol": "AAA", "return_20d": 0.10},
                {"symbol": "BBB", "return_20d": 0.02},
                {"symbol": "CCC", "return_20d": 0.30},
            ]
        ),
    )

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 80.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"growth": 85},
            "advanced_valuation": {"peg": 1.5, "peg_rating": "good"},
        },
        "BBB": {
            "comprehensive_score": 78.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"growth": 75},
            "advanced_valuation": {"peg": 3.0, "peg_rating": "high"},
        },
        "CCC": {
            "comprehensive_score": 95.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"growth": 60},
            "advanced_valuation": {"peg": 1.2, "peg_rating": "good"},
        },
    }
    indicators = {
        "AAA": {"rsi": 65.0, "macd_signal": 1.0, "ma_trend": "up"},
        "BBB": {"rsi": 55.0, "macd_signal": 1.0, "ma_trend": "up"},
        "CCC": {"rsi": 65.0, "macd_signal": 1.0, "ma_trend": "up"},
    }

    monkeypatch.setattr(
        StockSelector,
        "_fundamental_filter",
        lambda self, symbol, min_score, min_rating, trace_id=None: payloads[str(symbol)],
    )
    monkeypatch.setattr(
        StockSelector,
        "_get_basic_technical_indicators",
        lambda self, symbol: indicators[str(symbol)],
    )

    out = selector.select_stocks(_make_market_data(), trader_type="trend")

    assert out == ["AAA", "BBB"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "BBB"]
    assert last.get("scores") == [98.0, 79.0]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "trend"
    assert diag.get("fundamental_data_mode") == "comprehensive"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2


def test_trend_lane_zero_behavior_daily_basic_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: True)
    monkeypatch.setattr(
        StockSelector,
        "_compute_local_market_features_from_snapshots",
        lambda self, symbols, as_of_yyyymmdd: pd.DataFrame(
            [
                {"symbol": "AAA", "return_20d": 0.10},
                {"symbol": "BBB", "return_20d": -0.05},
                {"symbol": "CCC", "return_20d": 0.20},
            ]
        ),
    )

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 70.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "scores": {"growth": 0},
            "advanced_valuation": {"peg": None, "peg_rating": "N/A"},
        },
        "BBB": {
            "comprehensive_score": 68.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "scores": {"growth": 0},
            "advanced_valuation": {"peg": None, "peg_rating": "N/A"},
        },
        "CCC": {
            "comprehensive_score": 75.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "scores": {"growth": 0},
            "advanced_valuation": {"peg": None, "peg_rating": "N/A"},
        },
    }
    indicators = {
        "AAA": {"rsi": 62.0, "macd_signal": 1.0, "ma_trend": "up"},
        "BBB": {"rsi": 58.0, "macd_signal": 1.0, "ma_trend": "up"},
        "CCC": {"rsi": 80.0, "macd_signal": 1.0, "ma_trend": "up"},
    }

    monkeypatch.setattr(
        StockSelector,
        "_fundamental_filter",
        lambda self, symbol, min_score, min_rating, trace_id=None: payloads[str(symbol)],
    )
    monkeypatch.setattr(
        StockSelector,
        "_get_basic_technical_indicators",
        lambda self, symbol: indicators[str(symbol)],
    )

    out = selector.select_stocks(_make_market_data(), trader_type="trend")

    assert out == ["AAA", "BBB"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "BBB"]
    assert last.get("scores") == [78.0, 68.0]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "trend"
    assert diag.get("fundamental_data_mode") == "daily_basic"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2


def test_trend_lane_zero_behavior_skips_symbol_when_technical_check_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: False)
    monkeypatch.setattr(
        StockSelector,
        "_compute_local_market_features_from_snapshots",
        lambda self, symbols, as_of_yyyymmdd: pd.DataFrame(
            [
                {"symbol": "AAA", "return_20d": 0.10},
                {"symbol": "BBB", "return_20d": 0.02},
                {"symbol": "CCC", "return_20d": 0.05},
            ]
        ),
    )

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 80.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"growth": 85},
            "advanced_valuation": {"peg": 1.5, "peg_rating": "good"},
        },
        "BBB": {
            "comprehensive_score": 78.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"growth": 75},
            "advanced_valuation": {"peg": 1.8, "peg_rating": "good"},
        },
        "CCC": {
            "comprehensive_score": 77.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"growth": 72},
            "advanced_valuation": {"peg": 2.5, "peg_rating": "mid"},
        },
    }
    indicators = {
        "AAA": {"rsi": 65.0, "macd_signal": 1.0, "ma_trend": "up"},
        "BBB": {"rsi": 55.0, "macd_signal": 0.0, "ma_trend": "neutral"},
        "CCC": {"rsi": 61.0, "macd_signal": 1.0, "ma_trend": "up"},
    }

    monkeypatch.setattr(
        StockSelector,
        "_fundamental_filter",
        lambda self, symbol, min_score, min_rating, trace_id=None: payloads[str(symbol)],
    )
    monkeypatch.setattr(
        StockSelector,
        "_get_basic_technical_indicators",
        lambda self, symbol: indicators[str(symbol)],
    )

    out = selector.select_stocks(_make_market_data(), trader_type="trend")

    assert out == ["AAA", "CCC"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "CCC"]
    assert last.get("scores") == [98.0, 82.5]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "trend"
    assert diag.get("fundamental_data_mode") == "comprehensive"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2

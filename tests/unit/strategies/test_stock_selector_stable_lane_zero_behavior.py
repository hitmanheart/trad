"""
文件路径：tests/unit/strategies/test_stock_selector_stable_lane_zero_behavior.py
文件名：test_stock_selector_stable_lane_zero_behavior.py
文件职责：为 P3-G0 提供 stable lane 的固定 fixture 零行为断言，锁定选股结果与关键 diagnostics。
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


def test_stable_lane_zero_behavior_comprehensive_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: False)
    monkeypatch.setattr(
        StockSelector,
        "_compute_local_market_features_from_snapshots",
        lambda self, symbols, as_of_yyyymmdd: pd.DataFrame(),
    )

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 91.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"health": 88},
            "ratings": {"health": "A", "profitability": "A+"},
            "risk_assessment": {"risk_level": "low"},
            "advanced_valuation": {"dividend_rating": "high"},
        },
        "BBB": {
            "comprehensive_score": 89.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"health": 82},
            "ratings": {"health": "A+", "profitability": "A"},
            "risk_assessment": {"risk_level": "low"},
            "advanced_valuation": {"dividend_rating": "medium"},
        },
        "CCC": {
            "comprehensive_score": 95.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"health": 70},
            "ratings": {"health": "B", "profitability": "B"},
            "risk_assessment": {"risk_level": "high"},
            "advanced_valuation": {"dividend_rating": "low"},
        },
    }

    def _fake_fundamental_filter(
        self: StockSelector,
        symbol: str,
        min_score: float,
        min_rating: str,
        trace_id: str | None = None,
    ) -> dict[str, object] | None:
        _ = self, min_score, min_rating, trace_id
        return payloads[str(symbol)]

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _fake_fundamental_filter)

    out = selector.select_stocks(_make_market_data(), trader_type="stable")

    assert out == ["AAA", "BBB"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "BBB"]
    assert last.get("scores") == [101.0, 96.0]
    assert last.get("used_moe") is False
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "stable"
    assert diag.get("fundamental_data_mode") == "comprehensive"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2


def test_stable_lane_zero_behavior_daily_basic_mode(monkeypatch: pytest.MonkeyPatch) -> None:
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
                {
                    "symbol": "AAA",
                    "avg_amount_60d": 6000.0,
                    "close_latest": 10.0,
                    "volatility_20d": 0.02,
                    "float_mv_billion": 100.0,
                },
                {
                    "symbol": "BBB",
                    "avg_amount_60d": 8000.0,
                    "close_latest": 12.0,
                    "volatility_20d": 0.05,
                    "float_mv_billion": 50.0,
                },
                {
                    "symbol": "CCC",
                    "avg_amount_60d": 3000.0,
                    "close_latest": 8.0,
                    "volatility_20d": 0.01,
                    "float_mv_billion": 80.0,
                },
            ]
        ),
    )

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 70.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "advanced_valuation": {"dividend_rating": "high"},
        },
        "BBB": {
            "comprehensive_score": 68.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "advanced_valuation": {"dividend_rating": "medium"},
        },
        "CCC": {
            "comprehensive_score": 99.0,
            "rating": "A",
            "data_mode": "daily_basic",
            "advanced_valuation": {"dividend_rating": "high"},
        },
    }

    def _fake_fundamental_filter(
        self: StockSelector,
        symbol: str,
        min_score: float,
        min_rating: str,
        trace_id: str | None = None,
    ) -> dict[str, object] | None:
        _ = self, min_score, min_rating, trace_id
        return payloads[str(symbol)]

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _fake_fundamental_filter)

    out = selector.select_stocks(_make_market_data(), trader_type="stable")

    assert out == ["AAA", "BBB"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "BBB"]
    assert last.get("scores") == [79.33333333333333, 71.33333333333333]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "stable"
    assert diag.get("fundamental_data_mode") == "daily_basic"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2


def test_stable_lane_zero_behavior_skips_bad_symbol_and_keeps_order(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: False)
    monkeypatch.setattr(
        StockSelector,
        "_compute_local_market_features_from_snapshots",
        lambda self, symbols, as_of_yyyymmdd: pd.DataFrame(),
    )

    payloads: dict[str, dict[str, object] | Exception | None] = {
        "AAA": {
            "comprehensive_score": 91.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"health": 88},
            "ratings": {"health": "A", "profitability": "A+"},
            "risk_assessment": {"risk_level": "low"},
            "advanced_valuation": {"dividend_rating": "high"},
        },
        "BBB": RuntimeError("bad symbol"),
        "CCC": {
            "comprehensive_score": 89.0,
            "rating": "A",
            "data_mode": "comprehensive",
            "scores": {"health": 82},
            "ratings": {"health": "A+", "profitability": "A"},
            "risk_assessment": {"risk_level": "low"},
            "advanced_valuation": {"dividend_rating": "medium"},
        },
    }

    def _fake_fundamental_filter(
        self: StockSelector,
        symbol: str,
        min_score: float,
        min_rating: str,
        trace_id: str | None = None,
    ) -> dict[str, object] | None:
        _ = self, min_score, min_rating, trace_id
        payload = payloads[str(symbol)]
        if isinstance(payload, Exception):
            raise payload
        return payload

    monkeypatch.setattr(StockSelector, "_fundamental_filter", _fake_fundamental_filter)

    out = selector.select_stocks(_make_market_data(), trader_type="stable")

    assert out == ["AAA", "CCC"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "CCC"]
    assert last.get("scores") == [101.0, 96.0]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "stable"
    assert diag.get("fundamental_data_mode") == "comprehensive"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2

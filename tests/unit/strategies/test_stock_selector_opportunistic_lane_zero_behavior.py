"""
文件路径：tests/unit/strategies/test_stock_selector_opportunistic_lane_zero_behavior.py
文件名：test_stock_selector_opportunistic_lane_zero_behavior.py
文件职责：为 P3-G0 提供 opportunistic lane 的固定 fixture 零行为断言，锁定低估奖励、排序与关键 diagnostics。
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


def test_opportunistic_lane_zero_behavior_undervaluation_bonus(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: False)

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 70.0,
            "rating": "B",
            "data_mode": "comprehensive",
            "advanced_valuation": {
                "peg": 0.8,
                "peg_rating": "undervalued",
                "ev_ebitda_rating": "undervalued",
            },
        },
        "BBB": {
            "comprehensive_score": 78.0,
            "rating": "B",
            "data_mode": "comprehensive",
            "advanced_valuation": {
                "peg": 1.5,
                "peg_rating": "fair",
                "ev_ebitda_rating": "fair",
            },
        },
        "CCC": {
            "comprehensive_score": 74.0,
            "rating": "B",
            "data_mode": "comprehensive",
            "advanced_valuation": {
                "peg": 0.9,
                "peg_rating": "undervalued",
                "ev_ebitda_rating": "fair",
            },
        },
    }
    monkeypatch.setattr(
        StockSelector,
        "_fundamental_filter",
        lambda self, symbol, min_score, min_rating, trace_id=None: payloads[str(symbol)],
    )

    out = selector.select_stocks(_make_market_data(), trader_type="opportunistic")

    assert out == ["AAA", "CCC", "BBB"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("selections") == ["AAA", "CCC", "BBB"]
    assert last.get("scores") == [90.0, 84.0, 78.0]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "opportunistic"
    assert diag.get("fundamental_data_mode") == "comprehensive"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 3


def test_opportunistic_lane_zero_behavior_daily_basic_diagnostics(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: True)

    payloads: dict[str, dict[str, object] | None] = {
        "AAA": {
            "comprehensive_score": 70.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "advanced_valuation": {
                "peg": None,
                "peg_rating": "N/A",
                "ev_ebitda_rating": "N/A",
            },
        },
        "BBB": {
            "comprehensive_score": 72.0,
            "rating": "B",
            "data_mode": "daily_basic",
            "advanced_valuation": {
                "peg": None,
                "peg_rating": "N/A",
                "ev_ebitda_rating": "N/A",
            },
        },
    }
    monkeypatch.setattr(
        StockSelector,
        "_fundamental_filter",
        lambda self, symbol, min_score, min_rating, trace_id=None: payloads[str(symbol)],
    )

    out = selector.select_stocks(_make_market_data(), trader_type="opportunistic")

    assert out == ["BBB", "AAA"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("scores") == [72.0, 70.0]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "opportunistic"
    assert diag.get("fundamental_data_mode") == "daily_basic"
    assert diag.get("candidate_count") == 2
    assert diag.get("scored_count") == 2


def test_opportunistic_lane_zero_behavior_skips_bad_symbol(monkeypatch: pytest.MonkeyPatch) -> None:
    selector = StockSelector({}, market_judge=_market_judge())
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date("2026-05-20")

    monkeypatch.setattr(StockSelector, "_select_stocks_lgbm_ranker", lambda *args, **kwargs: None)
    monkeypatch.setattr(StockSelector, "_uses_daily_basic_fundamental_only", lambda self: False)

    payloads: dict[str, dict[str, object] | Exception | None] = {
        "AAA": {
            "comprehensive_score": 70.0,
            "rating": "B",
            "data_mode": "comprehensive",
            "advanced_valuation": {
                "peg": 0.8,
                "peg_rating": "undervalued",
                "ev_ebitda_rating": "undervalued",
            },
        },
        "BBB": RuntimeError("bad symbol"),
        "CCC": {
            "comprehensive_score": 74.0,
            "rating": "B",
            "data_mode": "comprehensive",
            "advanced_valuation": {
                "peg": 0.9,
                "peg_rating": "undervalued",
                "ev_ebitda_rating": "fair",
            },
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

    out = selector.select_stocks(_make_market_data(), trader_type="opportunistic")

    assert out == ["AAA", "CCC"]
    last = _require_mapping(selector.get_last_selection_payload())
    assert last.get("scores") == [90.0, 84.0]
    diag = _require_mapping(last["diagnostics"])
    assert diag.get("selection_kind") == "opportunistic"
    assert diag.get("fundamental_data_mode") == "comprehensive"
    assert diag.get("candidate_count") == 3
    assert diag.get("scored_count") == 2

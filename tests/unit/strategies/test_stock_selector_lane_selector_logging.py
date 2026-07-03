"""
文件路径：tests/unit/strategies/test_stock_selector_lane_selector_logging.py
文件名：test_stock_selector_lane_selector_logging.py
文件职责：覆盖 stock_selector_trader_lane_selectors.py 本轮 G004 日志位点，确保参数化日志替换后原有 lane 可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
import pytest

from strategies.stock_selector import StockSelector


class _SelectorStub(StockSelector):
    def __init__(self, stock_pool: list[str] | None = None) -> None:
        self.stock_pool = stock_pool
        self.config: dict[str, Any] = {}
        self._pending_scores: list[float] | None = None
        self._pending_diagnostics: dict[str, Any] | None = None
        self._pending_used_supervised = False

    def _get_as_of_yyyymmdd(self) -> str:
        return "20260110"

    def _uses_daily_basic_fundamental_only(self) -> bool:
        return False

    def _compute_local_market_features_from_snapshots(
        self,
        *,
        symbols: list[str],
        as_of_yyyymmdd: str,
        window_trade_days: int = 20,
        return_trade_days: int = 5,
        vol_trade_days: int = 20,
    ) -> pd.DataFrame:
        _ = symbols, as_of_yyyymmdd, window_trade_days, return_trade_days, vol_trade_days
        return pd.DataFrame()

    def _fundamental_filter(
        self,
        symbol: str,
        min_score: float = 60.0,
        min_rating: str = "B",
        trace_id: str | None = None,
    ) -> dict[str, Any] | None:
        _ = symbol, min_score, min_rating, trace_id
        return {
            "comprehensive_score": 81.0,
            "rating": "A",
            "scores": {"health": 88.0, "growth": 82.0},
            "ratings": {"health": "A", "profitability": "A"},
            "risk_assessment": {"risk_level": "low"},
            "advanced_valuation": {"peg_rating": "undervalued"},
        }

    def _get_basic_technical_indicators(self, symbol: str) -> dict[str, Any]:
        _ = symbol
        return {"rsi": 55.0, "macd_signal": 1.2, "ma_trend": "up"}


def test_build_trend_lane_score_row_logging_branches(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selector = _SelectorStub(["AAA"])

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(
        selector,
        "_fundamental_filter",
        lambda symbol, **kwargs: {
            "scores": {"growth": 60},
            "comprehensive_score": 80.0,
            "rating": "A",
        },
    )
    assert selector._select_trend_stocks({}, trace_id="trace-low-growth") == []
    assert "[AAA] 成长性不足 - 成长评分:60.0 (要求>70) [trace_id=trace-low-growth]" in caplog.text

    caplog.clear()
    monkeypatch.setattr(
        selector,
        "_fundamental_filter",
        lambda symbol, **kwargs: {
            "scores": {"growth": 85},
            "comprehensive_score": 80.0,
            "rating": "A",
        },
    )
    monkeypatch.setattr(
        selector,
        "_get_basic_technical_indicators",
        lambda symbol: {
            "rsi": 80.0,
            "macd_signal": -1.0,
            "ma_trend": "down",
        },
    )
    assert selector._select_trend_stocks({}, trace_id="trace-no-tech") == []
    assert "[AAA] 技术趋势不确认 - RSI:80.0, MACD:-1.00, MA趋势:down [trace_id=trace-no-tech]" in caplog.text

    caplog.clear()
    monkeypatch.setattr(
        selector,
        "_get_basic_technical_indicators",
        lambda symbol: (_ for _ in ()).throw(RuntimeError("ti boom")),
    )
    assert selector._select_trend_stocks({}, trace_id="trace-tech-error") == []
    assert "[AAA] 技术指标计算失败: ti boom [trace_id=trace-tech-error]" in caplog.text


def test_lane_selector_warning_logs_when_stock_pool_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = _SelectorStub(None)
    market_data = pd.DataFrame()

    caplog.set_level(logging.WARNING)

    assert selector._select_explorer_stocks(
        market_env={},
        market_data=market_data,
        trace_id="trace-explorer-missing",
    ) == []
    assert selector._select_stable_stocks({}, trace_id="trace-stable-missing") == []
    assert selector._select_trend_stocks({}, trace_id="trace-trend-missing") == []
    assert selector._select_opportunistic_stocks(
        {},
        trace_id="trace-opportunistic-missing",
    ) == []

    assert "股票池未设置 [trace_id=trace-explorer-missing]" in caplog.text
    assert "股票池未设置 [trace_id=trace-stable-missing]" in caplog.text
    assert "股票池未设置 [trace_id=trace-trend-missing]" in caplog.text
    assert "股票池未设置 [trace_id=trace-opportunistic-missing]" in caplog.text


def test_stable_lane_logging_paths(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selector = _SelectorStub(["AAA"])

    caplog.set_level(logging.DEBUG)

    monkeypatch.setattr(
        selector,
        "_fundamental_filter",
        lambda symbol, **kwargs: {
            "comprehensive_score": 81.0,
            "rating": "A",
            "scores": {"health": 70.0},
            "ratings": {"health": "B", "profitability": "B"},
            "risk_assessment": {"risk_level": "high"},
            "advanced_valuation": {},
        },
    )
    assert selector._select_stable_stocks({}, trace_id="trace-stable-filtered") == []
    assert (
        "[AAA] 不符合稳健型标准 - 健康:70.0/B, 盈利:B, 风险:high [trace_id=trace-stable-filtered]"
        in caplog.text
    )

    caplog.clear()
    monkeypatch.setattr(
        selector,
        "_fundamental_filter",
        lambda symbol, **kwargs: (_ for _ in ()).throw(RuntimeError("row boom")),
    )
    assert selector._select_stable_stocks({}, trace_id="trace-stable-row-error") == []
    assert "处理股票 AAA 时发生错误 [trace_id=trace-stable-row-error]: row boom" in caplog.text

    caplog.clear()
    selector = _SelectorStub(["AAA"])
    selected = selector._select_stable_stocks({}, trace_id="trace-stable-success")
    assert selected == ["AAA"]
    assert "稳健型股票选择完成，共选出 1 只股票 （候选1只） [trace_id=trace-stable-success]" in caplog.text
    assert "Top稳健股: AAA - 评分81.0 (综合81.0 + 稳健奖励), 评级A, 健康A, 盈利A, 风险low [trace_id=trace-stable-success]" in caplog.text

    caplog.clear()
    selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        selector,
        "_get_as_of_yyyymmdd",
        lambda: (_ for _ in ()).throw(RuntimeError("stable top boom")),
    )
    assert selector._select_stable_stocks({}, trace_id="trace-stable-top-error") == []
    assert "选择稳健型股票时发生错误 [trace_id=trace-stable-top-error]: stable top boom" in caplog.text


def test_trend_and_opportunistic_lane_logging_paths(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.INFO)

    trend_selector = _SelectorStub(["AAA"])
    assert trend_selector._select_trend_stocks({}, trace_id="trace-trend-success") == ["AAA"]
    assert "趋势型选股完成，选中 1 只股票 （候选1只） [trace_id=trace-trend-success]" in caplog.text
    assert "Top趋势股: AAA - 评分86.0 (综合81.0 + 趋势奖励), 评级A, 成长82.0, PEG:undervalued, RSI:55.0 [trace_id=trace-trend-success]" in caplog.text

    caplog.clear()
    trend_selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        trend_selector,
        "_fundamental_filter",
        lambda symbol, **kwargs: (_ for _ in ()).throw(RuntimeError("trend row boom")),
    )
    assert trend_selector._select_trend_stocks({}, trace_id="trace-trend-row-error") == []
    assert "计算股票 AAA 时出错 [trace_id=trace-trend-row-error]: trend row boom" in caplog.text

    caplog.clear()
    trend_selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        trend_selector,
        "_get_as_of_yyyymmdd",
        lambda: (_ for _ in ()).throw(RuntimeError("trend top boom")),
    )
    assert trend_selector._select_trend_stocks({}, trace_id="trace-trend-top-error") == []
    assert "选择趋势型股票时发生错误 [trace_id=trace-trend-top-error]: trend top boom" in caplog.text

    caplog.clear()
    opp_selector = _SelectorStub(["AAA"])
    assert opp_selector._select_opportunistic_stocks({}, trace_id="trace-opp-success") == ["AAA"]
    assert "机会型选股完成，选中 1 只股票 （候选1只） [trace_id=trace-opp-success]" in caplog.text
    assert "Top机会股: AAA - 评分91.0 (综合81.0 + 低估奖励), 评级A, PEG:undervalued [trace_id=trace-opp-success]" in caplog.text

    caplog.clear()
    opp_selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        opp_selector,
        "_fundamental_filter",
        lambda symbol, **kwargs: (_ for _ in ()).throw(RuntimeError("opp row boom")),
    )
    assert opp_selector._select_opportunistic_stocks({}, trace_id="trace-opp-row-error") == []
    assert "分析股票 AAA 基本面时出错 [trace_id=trace-opp-row-error]: opp row boom" in caplog.text

    caplog.clear()
    opp_selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        opp_selector,
        "_get_as_of_yyyymmdd",
        lambda: (_ for _ in ()).throw(RuntimeError("opp top boom")),
    )
    assert opp_selector._select_opportunistic_stocks({}, trace_id="trace-opp-top-error") == []
    assert "选择机会型股票时发生错误 [trace_id=trace-opp-top-error]: opp top boom" in caplog.text

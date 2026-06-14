"""
文件路径：tests/unit/strategies/test_stock_selector_lane_selector_logging.py
文件名：test_stock_selector_lane_selector_logging.py
文件职责：覆盖 stock_selector_trader_lane_selectors.py 本轮 G004 日志位点，确保参数化日志替换后原有 lane 可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from strategies.stock_selector_modules import stock_selector_trader_lane_selectors as lane_module


class _SelectorStub:
    def __init__(self, stock_pool: list[str] | None = None) -> None:
        self.stock_pool = stock_pool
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
    ) -> pd.DataFrame:
        _ = symbols, as_of_yyyymmdd
        return pd.DataFrame()

    def _fundamental_filter(self, symbol: str, **kwargs: Any) -> dict[str, Any] | None:
        _ = kwargs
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
) -> None:
    selector = _SelectorStub(["AAA"])
    local_feats = pd.DataFrame()

    caplog.set_level(logging.DEBUG)
    assert lane_module._build_trend_lane_score_row(
        selector,
        symbol="AAA",
        analysis={"scores": {"growth": 60}, "comprehensive_score": 80.0, "rating": "A"},
        data_mode="comprehensive",
        local_feats=local_feats,
        trace_id="trace-low-growth",
    ) is None
    assert "[AAA] 成长性不足 - 成长评分:60.0 (要求>70) [trace_id=trace-low-growth]" in caplog.text

    caplog.clear()
    selector._get_basic_technical_indicators = lambda symbol: {  # type: ignore[method-assign]
        "rsi": 80.0,
        "macd_signal": -1.0,
        "ma_trend": "down",
    }
    assert lane_module._build_trend_lane_score_row(
        selector,
        symbol="AAA",
        analysis={"scores": {"growth": 85}, "comprehensive_score": 80.0, "rating": "A"},
        data_mode="comprehensive",
        local_feats=local_feats,
        trace_id="trace-no-tech",
    ) is None
    assert "[AAA] 技术趋势不确认 - RSI:80.0, MACD:-1.00, MA趋势:down [trace_id=trace-no-tech]" in caplog.text

    caplog.clear()
    selector._get_basic_technical_indicators = lambda symbol: (_ for _ in ()).throw(RuntimeError("ti boom"))  # type: ignore[method-assign]
    assert lane_module._build_trend_lane_score_row(
        selector,
        symbol="AAA",
        analysis={"scores": {"growth": 85}, "comprehensive_score": 80.0, "rating": "A"},
        data_mode="comprehensive",
        local_feats=local_feats,
        trace_id="trace-tech-error",
    ) is None
    assert "[AAA] 技术指标计算失败: ti boom [trace_id=trace-tech-error]" in caplog.text


def test_lane_selector_warning_logs_when_stock_pool_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = _SelectorStub(None)
    market_data = pd.DataFrame()

    caplog.set_level(logging.WARNING)

    assert lane_module._select_explorer_stocks(
        selector,
        market_env={},
        market_data=market_data,
        trace_id="trace-explorer-missing",
    ) == []
    assert lane_module._select_stable_stocks(selector, {}, trace_id="trace-stable-missing") == []
    assert lane_module._select_trend_stocks(selector, {}, trace_id="trace-trend-missing") == []
    assert lane_module._select_opportunistic_stocks(
        selector,
        {},
        trace_id="trace-opportunistic-missing",
    ) == []

    assert "股票池未设置 [trace_id=trace-explorer-missing]" in caplog.text
    assert "股票池未设置 [trace_id=trace-stable-missing]" in caplog.text
    assert "股票池未设置 [trace_id=trace-trend-missing]" in caplog.text
    assert "股票池未设置 [trace_id=trace-opportunistic-missing]" in caplog.text


def test_stable_lane_logging_paths(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = _SelectorStub(["AAA"])

    caplog.set_level(logging.DEBUG)

    monkeypatch.setattr(
        lane_module,
        "_build_stable_lane_score_row",
        lambda **kwargs: None,
    )
    assert lane_module._select_stable_stocks(selector, {}, trace_id="trace-stable-filtered") == []
    assert (
        "[AAA] 不符合稳健型标准 - 健康:88.0/A, 盈利:A, 风险:low [trace_id=trace-stable-filtered]"
        in caplog.text
    )

    caplog.clear()
    selector._fundamental_filter = lambda symbol, **kwargs: (_ for _ in ()).throw(RuntimeError("row boom"))  # type: ignore[method-assign]
    assert lane_module._select_stable_stocks(selector, {}, trace_id="trace-stable-row-error") == []
    assert "处理股票 AAA 时发生错误 [trace_id=trace-stable-row-error]: row boom" in caplog.text

    caplog.clear()
    selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        lane_module,
        "_build_stable_lane_score_row",
        lambda **kwargs: {
            "symbol": "AAA",
            "score": 92.0,
            "comprehensive_score": 81.0,
            "rating": "A",
            "health_rating": "A",
            "profitability_rating": "A",
            "risk_level": "low",
        },
    )
    selected = lane_module._select_stable_stocks(selector, {}, trace_id="trace-stable-success")
    assert selected == ["AAA"]
    assert "稳健型股票选择完成，共选出 1 只股票 （候选1只） [trace_id=trace-stable-success]" in caplog.text
    assert "Top稳健股: AAA - 评分92.0 (综合81.0 + 稳健奖励), 评级A, 健康A, 盈利A, 风险low [trace_id=trace-stable-success]" in caplog.text

    caplog.clear()
    selector = _SelectorStub(["AAA"])
    selector._get_as_of_yyyymmdd = lambda: (_ for _ in ()).throw(RuntimeError("stable top boom"))  # type: ignore[method-assign]
    assert lane_module._select_stable_stocks(selector, {}, trace_id="trace-stable-top-error") == []
    assert "选择稳健型股票时发生错误 [trace_id=trace-stable-top-error]: stable top boom" in caplog.text


def test_trend_and_opportunistic_lane_logging_paths(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    trend_selector = _SelectorStub(["AAA"])
    monkeypatch.setattr(
        lane_module,
        "_build_trend_lane_score_row",
        lambda *args, **kwargs: {
            "symbol": "AAA",
            "score": 95.0,
            "comprehensive_score": 83.0,
            "rating": "A",
            "growth_score": 90.0,
            "peg_rating": "undervalued",
            "rsi": 55.0,
        },
    )
    assert lane_module._select_trend_stocks(trend_selector, {}, trace_id="trace-trend-success") == ["AAA"]
    assert "趋势型选股完成，选中 1 只股票 （候选1只） [trace_id=trace-trend-success]" in caplog.text
    assert "Top趋势股: AAA - 评分95.0 (综合83.0 + 趋势奖励), 评级A, 成长90.0, PEG:undervalued, RSI:55.0 [trace_id=trace-trend-success]" in caplog.text

    caplog.clear()
    trend_selector = _SelectorStub(["AAA"])
    trend_selector._fundamental_filter = lambda symbol, **kwargs: (_ for _ in ()).throw(RuntimeError("trend row boom"))  # type: ignore[method-assign]
    assert lane_module._select_trend_stocks(trend_selector, {}, trace_id="trace-trend-row-error") == []
    assert "计算股票 AAA 时出错 [trace_id=trace-trend-row-error]: trend row boom" in caplog.text

    caplog.clear()
    trend_selector = _SelectorStub(["AAA"])
    trend_selector._get_as_of_yyyymmdd = lambda: (_ for _ in ()).throw(RuntimeError("trend top boom"))  # type: ignore[method-assign]
    assert lane_module._select_trend_stocks(trend_selector, {}, trace_id="trace-trend-top-error") == []
    assert "选择趋势型股票时发生错误 [trace_id=trace-trend-top-error]: trend top boom" in caplog.text

    caplog.clear()
    opp_selector = _SelectorStub(["AAA"])
    assert lane_module._select_opportunistic_stocks(opp_selector, {}, trace_id="trace-opp-success") == ["AAA"]
    assert "机会型选股完成，选中 1 只股票 （候选1只） [trace_id=trace-opp-success]" in caplog.text
    assert "Top机会股: AAA - 评分91.0 (综合81.0 + 低估奖励), 评级A, PEG:undervalued [trace_id=trace-opp-success]" in caplog.text

    caplog.clear()
    opp_selector = _SelectorStub(["AAA"])
    opp_selector._fundamental_filter = lambda symbol, **kwargs: (_ for _ in ()).throw(RuntimeError("opp row boom"))  # type: ignore[method-assign]
    assert lane_module._select_opportunistic_stocks(opp_selector, {}, trace_id="trace-opp-row-error") == []
    assert "分析股票 AAA 基本面时出错 [trace_id=trace-opp-row-error]: opp row boom" in caplog.text

    caplog.clear()
    opp_selector = _SelectorStub(["AAA"])
    opp_selector._get_as_of_yyyymmdd = lambda: (_ for _ in ()).throw(RuntimeError("opp top boom"))  # type: ignore[method-assign]
    assert lane_module._select_opportunistic_stocks(opp_selector, {}, trace_id="trace-opp-top-error") == []
    assert "选择机会型股票时发生错误 [trace_id=trace-opp-top-error]: opp top boom" in caplog.text

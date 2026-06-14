"""
文件路径：tests/unit/strategies/test_stock_selector_fundamental_filter_logging.py
文件名：test_stock_selector_fundamental_filter_logging.py
文件职责：覆盖 stock_selector_fundamental_filters 中本轮 G004 日志位点，确保参数化日志替换后基本面过滤可观测语义不变。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
import pytest

from strategies.stock_selector import StockSelector


def _make_daily_basic(symbol: str = "AAA") -> pd.DataFrame:
    return pd.DataFrame([{"ts_code": symbol, "pe": 10.0}]).set_index("ts_code")


def test_fundamental_filter_logging_paths(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    selector = StockSelector({})
    monkeypatch.setattr(selector, "_get_as_of_yyyymmdd", lambda: "20260331")
    monkeypatch.setattr(selector, "_load_daily_basic_snapshot", lambda as_of: _make_daily_basic())

    caplog.set_level(logging.DEBUG)

    monkeypatch.setattr(
        selector,
        "_build_fundamental_analysis_from_daily_basic",
        lambda **kwargs: {"error": "analysis boom", **kwargs},
    )
    assert selector._fundamental_filter("AAA", trace_id="trace-error") is None
    assert "[AAA] 财务分析失败: analysis boom [trace_id=trace-error]" in caplog.text

    caplog.clear()
    monkeypatch.setattr(
        selector,
        "_build_fundamental_analysis_from_daily_basic",
        lambda **kwargs: {"comprehensive_score": 88.2, "rating": "A", **kwargs},
    )
    out = selector._fundamental_filter("AAA", min_score=60.0, min_rating="C", trace_id="trace-pass")
    assert out is not None
    assert "[AAA] 通过财务筛选 - 评分:88.2, 评级:A [trace_id=trace-pass]" in caplog.text

    caplog.clear()
    monkeypatch.setattr(
        selector,
        "_build_fundamental_analysis_from_daily_basic",
        lambda **kwargs: {"comprehensive_score": 58.6, "rating": "D", **kwargs},
    )
    assert selector._fundamental_filter("AAA", min_score=60.0, min_rating="C", trace_id="trace-fail") is None
    assert "[AAA] 未通过财务筛选 - 评分:58.6(要求≥60.0), 评级:D(要求≥C) [trace_id=trace-fail]" in caplog.text

    caplog.clear()

    def _raise_build(**kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        raise RuntimeError("build boom")

    monkeypatch.setattr(selector, "_build_fundamental_analysis_from_daily_basic", _raise_build)
    assert selector._fundamental_filter("AAA", trace_id="trace-exc") is None
    assert "[AAA] 财务筛选异常: build boom [trace_id=trace-exc]" in caplog.text

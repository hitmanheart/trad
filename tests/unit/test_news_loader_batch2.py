"""
文件路径：tests/unit/test_news_loader_batch2.py
文件名：test_news_loader_batch2.py
文件职责：验证本轮 news/loaders 小批量日志治理保持既有返回语义，并使用正式日志口径。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
import pytest

from news.loaders.baidu_economic_loader import BaiduEconomicLoader
from news.loaders.base_news_loader import BaseNewsLoader
from news.loaders.eastmoney_news_loader import EastMoneyNewsLoader


class _DummyLoader(BaseNewsLoader):
    def fetch_news_data(self, **kwargs: Any) -> list[dict[str, Any]]:
        return []

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        return []


def test_base_news_loader_validate_news_data_logs_warning_for_missing_required_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _DummyLoader()
    caplog.set_level(logging.WARNING)

    out = loader.validate_news_data([{"title": "missing fields"}])

    assert out == []
    assert "新闻数据缺少必需字段:" in caplog.text


def test_baidu_economic_loader_logs_error_and_falls_back_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = BaiduEconomicLoader()

    def _raise() -> pd.DataFrame:
        raise RuntimeError("baidu-down")

    monkeypatch.setattr("news.loaders.baidu_economic_loader.ak.news_economic_baidu", _raise)
    caplog.set_level(logging.ERROR)

    out = loader.fetch_news_data(limit=2)

    assert len(out) == 2
    assert out[0]["source"] == loader.source_name
    assert "从百度经济热点获取经济热点失败: baidu-down, 使用备选方案" in caplog.text


def test_eastmoney_news_loader_logs_warning_for_empty_dataframe(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = EastMoneyNewsLoader()
    monkeypatch.setattr(
        "news.loaders.eastmoney_news_loader.ak.stock_news_em",
        lambda *, symbol: pd.DataFrame(),
    )
    caplog.set_level(logging.WARNING)

    out = loader.fetch_news_data(symbol="000001")

    assert out == []
    assert "未获取到股票 000001 的新闻数据" in caplog.text

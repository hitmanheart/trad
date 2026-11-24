"""
文件路径：tests/unit/test_news_loader_batch2.py
文件名：test_news_loader_batch2.py
文件职责：验证本轮 news/loaders 小批量日志治理保持既有返回语义，并使用正式日志口径。
"""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from news.loaders import get_baidu_economic_loader
from news.loaders.base_news_loader import BaseNewsLoader, NewsRows
from news.loaders.eastmoney_news_loader import EastMoneyNewsLoader


class _DummyLoader(BaseNewsLoader):
    def fetch_news_data(self, **kwargs: object) -> NewsRows:
        return []

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        return []


def test_base_news_loader_validate_news_data_logs_warning_for_missing_required_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _DummyLoader()
    caplog.set_level(logging.WARNING)

    out = loader.validate_news_data([{"title": "missing fields"}])

    assert out == []
    assert "新闻数据缺少必需字段:" in caplog.text


def test_base_news_loader_annotations_are_not_open_any() -> None:
    assert BaseNewsLoader.fetch_news_data.__annotations__["return"] == NewsRows
    assert BaseNewsLoader.fetch_latest_news.__annotations__["return"] == NewsRows
    assert BaseNewsLoader.validate_news_data.__annotations__["return"] == NewsRows


def test_retained_baidu_loader_reports_unavailable_without_fabricating_news(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = get_baidu_economic_loader()()
    caplog.set_level(logging.WARNING)

    assert loader.fetch_policy_news(limit=2) == []
    assert "百度经济热点来源已停用，无可用数据" in caplog.text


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

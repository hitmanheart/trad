"""
文件路径：tests/unit/test_news_policy_analyzer_runtime.py
文件名：test_news_policy_analyzer_runtime.py
文件职责：验证 NewsPolicyAnalyzer 在获取最新新闻时会过滤坏数据、保留有效数据，并使用正式日志口径。
"""

from __future__ import annotations

import logging
from typing import Any, cast

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.analyzers.news_policy_baseloader import BaseNewsLoader


class _LoaderWithMalformedItem(BaseNewsLoader):
    def fetch_news_data(self, **kwargs: Any) -> list[Any]:
        return []

    def fetch_latest_news(self, *args: Any, **kwargs: Any) -> list[Any]:
        return [
            {
                "date": "2026-01-01 09:30:00",
                "title": "有效新闻",
                "content": "正文",
                "source": "新华社",
            },
            {
                "title": "坏数据",
                "content": "缺少日期和来源",
            },
        ]


class _EntityExtractorStub:
    def extract_entities_and_relations(self, text: str) -> tuple[list[Any], list[Any]]:
        return [], []


def test_news_policy_analyzer_fetch_latest_news_skips_malformed_items(
    caplog,
) -> None:
    analyzer = NewsPolicyAnalyzer(
        news_loader=_LoaderWithMalformedItem(),
        entity_extractor=cast(Any, _EntityExtractorStub()),
    )
    caplog.set_level(logging.WARNING)

    out = analyzer.fetch_latest_news()

    assert len(out) == 1
    assert str(out[0]["date"]) == "2026-01-01"
    assert out[0]["source"] == "新华社"
    assert "Skipping malformed news item:" in caplog.text

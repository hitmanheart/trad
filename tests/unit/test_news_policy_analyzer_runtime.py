"""
文件路径：tests/unit/test_news_policy_analyzer_runtime.py
文件名：test_news_policy_analyzer_runtime.py
文件职责：验证 NewsPolicyAnalyzer 在获取最新新闻时会过滤坏数据、保留有效数据，并使用正式日志口径。
"""

from __future__ import annotations

import logging
from typing import cast

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.analyzers.news_policy_baseloader import BaseNewsLoader, NewsRows
from news.entity_relation_extractor import EntityRelationExtractor


class _LoaderWithMalformedItem(BaseNewsLoader):
    def fetch_news_data(self, **kwargs: object) -> NewsRows:
        _ = kwargs
        return []

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        _ = start_date, end_date, kwargs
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
    def extract_entities_and_relations(self, text: str) -> tuple[list[object], list[object]]:
        _ = text
        return [], []


def test_news_policy_analyzer_fetch_latest_news_skips_malformed_items(
    caplog,
) -> None:
    analyzer = NewsPolicyAnalyzer(
        news_loader=_LoaderWithMalformedItem(),
        entity_extractor=cast(EntityRelationExtractor, _EntityExtractorStub()),
    )
    caplog.set_level(logging.WARNING)

    out = analyzer.fetch_latest_news()

    assert len(out) == 1
    assert str(out[0]["date"]) == "2026-01-01"
    assert out[0]["source"] == "新华社"
    assert "Skipping malformed news item:" in caplog.text

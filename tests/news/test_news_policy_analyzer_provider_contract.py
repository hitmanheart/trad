"""
File: tests/news/test_news_policy_analyzer_provider_contract.py
Purpose: Verify NewsPolicyAnalyzer and NewsFeatureProvider stay aligned.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast

import pytest

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.analyzers.news_policy_baseloader import BaseNewsLoader
from zservices.training.news_feature_provider_impl import NewsFeatureProvider


class EmptyNewsLoader(BaseNewsLoader):
    def fetch_latest_news(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []


class EmptyEntityExtractor:
    def extract_entities_and_relations(self, text: str) -> tuple[list[Any], list[Any]]:
        return [], []


def _make_analyzer() -> NewsPolicyAnalyzer:
    return NewsPolicyAnalyzer(
        news_loader=EmptyNewsLoader(),
        entity_extractor=cast(Any, EmptyEntityExtractor()),
    )


def test_news_policy_analyzer_loads_default_config() -> None:
    analyzer = _make_analyzer()

    assert analyzer.news_topics
    assert analyzer.source_weights["sources"]["新华社"] == pytest.approx(1.0)
    assert analyzer.source_weights["sources"]["国家数据局"] == pytest.approx(1.5)


def test_news_policy_analyzer_exposes_provider_query_methods() -> None:
    analyzer = _make_analyzer()
    analyzer.evaluate_news_impact(
        news_date=date(2026, 1, 1),
        title="央行降准支持流动性",
        content="公开市场操作提供流动性",
        source="新华社",
    )
    analyzer.evaluate_policy_impact(
        policy_date=date(2026, 1, 1),
        title="Fiscal policy delivers strong support",
        content="Positive stimulus improves growth expectations",
        source="财政部",
    )

    news_impacts = analyzer.get_daily_news_impact("2026-01-01")
    policy_impact = analyzer.get_policy_impact("2026-01-01")

    assert len(news_impacts) == 1
    assert news_impacts[0]["type"] == "news"
    assert policy_impact > 0.0


class ProviderAnalyzerStub:
    def get_daily_news_impact(self, date_str: str) -> list[dict[str, float]]:
        if date_str == "2026-01-01":
            return [{"impact_score": 0.2}, {"impact_score": 0.4}]
        return []

    def get_policy_impact(self, date_str: str) -> float:
        return 0.7 if date_str == "2026-01-01" else 0.0


def test_news_feature_provider_consumes_analyzer_query_methods() -> None:
    provider = NewsFeatureProvider()
    cast(Any, provider)._analyzer = ProviderAnalyzerStub()

    result = provider.get_news_policy_impact("000001", "2026-01-01", "2026-01-02")

    assert result["2026-01-01"]["news_impact"] == pytest.approx(0.3)
    assert result["2026-01-01"]["policy_impact"] == pytest.approx(0.7)
    assert result["2026-01-02"] == {"news_impact": 0.0, "policy_impact": 0.0}

"""INewsFeatureProvider 的最小实现（zservices 侧）。

说明：
- 训练域只依赖 Share 层接口，本实现负责桥接 news 子系统；
- 采用延迟导入，避免模块 import 阶段产生 I/O 或重依赖副作用；
- 若 news 依赖缺失/不可用，应在调用时 fail-fast 暴露。
"""

from __future__ import annotations

from typing import Protocol, cast

from share.interfaces import INewsFeatureProvider


class _NewsPolicyAnalyzerLike(Protocol):
    def get_daily_news_impact(self, target_date: str) -> list[dict[str, object]]: ...

    def get_policy_impact(self, target_date: str) -> float: ...


class _NullaryFactory(Protocol):
    def __call__(self) -> object: ...


class _NewsPolicyAnalyzerFactory(Protocol):
    def __call__(self, *, news_loader: object, entity_extractor: object) -> _NewsPolicyAnalyzerLike: ...


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


class NewsFeatureProvider(INewsFeatureProvider):
    def __init__(self) -> None:
        # 延迟初始化：在首次调用时创建 analyzer
        self._analyzer: _NewsPolicyAnalyzerLike | None = None

    def _get_analyzer(self) -> _NewsPolicyAnalyzerLike:
        if self._analyzer is not None:
            return self._analyzer
        from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
        from news.entity_relation_extractor import EntityRelationExtractor
        from news.loaders.akshare_news_loader import AkShareNewsLoader

        analyzer_factory = cast(_NewsPolicyAnalyzerFactory, NewsPolicyAnalyzer)
        news_loader_factory = cast(_NullaryFactory, AkShareNewsLoader)
        entity_extractor_factory = cast(_NullaryFactory, EntityRelationExtractor)
        self._analyzer = analyzer_factory(
            news_loader=news_loader_factory(),
            entity_extractor=entity_extractor_factory(),
        )
        return self._analyzer

    def get_news_policy_impact(
        self, symbol: str, start_date: str, end_date: str
    ) -> dict[str, dict[str, float]]:
        if not symbol:
            raise ValueError("symbol is required")
        if not start_date:
            raise ValueError("start_date is required")
        if not end_date:
            raise ValueError("end_date is required")

        import pandas as pd

        analyzer = self._get_analyzer()
        result: dict[str, dict[str, float]] = {}
        for dt in pd.date_range(start=start_date, end=end_date, freq="D"):
            date_str = dt.strftime("%Y-%m-%d")
            news_impacts = analyzer.get_daily_news_impact(date_str) or []
            avg_news_impact = (
                sum(_float_or_default(i.get("impact_score"), 0.0) for i in news_impacts) / len(news_impacts)
                if news_impacts
                else 0.0
            )
            policy_impact = _float_or_default(analyzer.get_policy_impact(date_str), 0.0)
            result[date_str] = {
                "news_impact": float(avg_news_impact),
                "policy_impact": float(policy_impact),
            }
        return result


__all__ = ["NewsFeatureProvider"]

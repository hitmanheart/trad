"""INewsFeatureProvider 的最小实现（zservices 侧）。

说明：
- 训练域只依赖 Share 层接口，本实现负责桥接 news 子系统；
- 采用延迟导入，避免模块 import 阶段产生 I/O 或重依赖副作用；
- 若 news 依赖缺失/不可用，应在调用时 fail-fast 暴露。
"""

from __future__ import annotations

from share.interfaces import INewsFeatureProvider


class NewsFeatureProvider(INewsFeatureProvider):
    def __init__(self) -> None:
        # 延迟初始化：在首次调用时创建 analyzer
        self._analyzer = None

    def _get_analyzer(self):
        if self._analyzer is not None:
            return self._analyzer
        from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
        from news.entity_relation_extractor import EntityRelationExtractor
        from news.loaders.akshare_news_loader import AkShareNewsLoader

        self._analyzer = NewsPolicyAnalyzer(
            news_loader=AkShareNewsLoader(),
            entity_extractor=EntityRelationExtractor(),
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
                sum(float(i.get("impact_score", 0.0)) for i in news_impacts) / len(news_impacts)
                if news_impacts
                else 0.0
            )
            policy_impact = float(analyzer.get_policy_impact(date_str) or 0.0)
            result[date_str] = {
                "news_impact": float(avg_news_impact),
                "policy_impact": float(policy_impact),
            }
        return result


__all__ = ["NewsFeatureProvider"]

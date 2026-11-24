"""保留旧百度经济热点调用入口。该数据源已停用。"""

from news.loaders.base_news_loader import NewsRows
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class BaiduEconomicLoader:
    """历史兼容入口。空列表表示该来源无可用事实。"""

    def __init__(self) -> None:
        self.source_name = "百度经济热点"
        self.source_weight = 0.9

    def fetch_news_data(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
    ) -> NewsRows:
        """保留旧参数，返回空列表并记录来源不可用。"""
        logger.warning("%s来源已停用，无可用数据", self.source_name)
        return []

    def fetch_policy_news(self, limit: int = 30) -> NewsRows:
        """保留旧政策新闻入口。"""
        return self.fetch_news_data(limit=limit)

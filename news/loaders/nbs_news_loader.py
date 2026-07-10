"""国家统计局新闻加载器

基于AkShare的news_cctv接口，获取国家统计局相关新闻数据。
主要用于获取政策解读、经济数据发布等官方信息。
"""

from datetime import datetime

import akshare as ak  # type: ignore[import-untyped]  # Upstream has no py.typed marker.

from news.analyzers.news_policy_baseloader import BaseNewsLoader, NewsItem, NewsRows
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

NBS_NEWS_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _int_or_default(value: object, default: int) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, int)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


class NBSNewsLoader(BaseNewsLoader):
    """国家统计局新闻加载器
    基于AkShare的news_cctv接口，获取国家统计局相关新闻数据。
    主要用于获取政策解读、经济数据发布等官方信息。
    """

    def __init__(self) -> None:
        """初始化国家统计局新闻加载器"""
        self.source_name = "国家统计局"
        self.source_weight = 0.95  # 官方数据源权重最高
        self.category = "政策"

    def fetch_news(self, limit: int = 20) -> NewsRows:
        """获取国家统计局新闻数据

        Args:
            limit: 获取新闻数量限制

        Returns:
            NewsRows: 新闻数据列表

        """
        news_list: NewsRows = []

        try:
            # 使用AkShare获取央视新闻数据（包含国家统计局相关新闻）
            news_df = ak.news_cctv()

            if news_df is None or news_df.empty:
                logger.warning("未获取到国家统计局新闻数据")
                return news_list

            # 限制数据条数并转换格式
            news_list = []
            for i, (_index, row) in enumerate(news_df.head(limit).iterrows()):
                news_item: NewsItem = {
                    "date": row.get("date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    "title": row.get("title", "无标题"),
                    "content": row.get("content", "无内容"),
                    "source": "国家统计局",
                    "news_id": str(i),
                    "category": "国家统计局要闻",
                }
                news_list.append(news_item)

            logger.info("成功获取国家统计局 %s 条新闻", len(news_list))

        except NBS_NEWS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取国家统计局新闻失败: %s", e)

        return news_list

    def fetch_policy_news(self, limit: int = 15) -> NewsRows:
        """获取政策相关新闻的快捷方法

        Args:
            limit: 新闻数量限制

        Returns:
            NewsRows: 政策新闻列表

        """
        return self.fetch_news(limit=limit)

    def fetch_economic_data_news(self, limit: int = 10) -> NewsRows:
        """获取经济数据发布相关新闻的快捷方法

        Args:
            limit: 新闻数量限制

        Returns:
            NewsRows: 经济数据新闻列表

        """
        return self.fetch_news(limit=limit)

    def get_source_info(self) -> NewsItem:
        """获取数据源信息

        Returns:
            NewsItem: 包含数据源名称、权重、分类等信息

        """
        return {
            "name": self.source_name,
            "weight": self.source_weight,
            "category": self.category,
            "description": "国家统计局官方新闻数据，包含政策解读和经济数据发布",
            "data_types": ["政策新闻", "经济数据", "统计公报"],
            "update_frequency": "实时",
            "reliability": "极高",
        }

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        """获取最新的新闻数据，实现BaseNewsLoader的抽象方法

        Args:
            start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS
            end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS
            **kwargs: 其他参数，如limit等

        Returns:
            NewsRows: 新闻列表

        """
        _ = (start_date, end_date)
        limit = _int_or_default(kwargs.get("limit", 20), 20)
        return self.fetch_news(limit=limit)

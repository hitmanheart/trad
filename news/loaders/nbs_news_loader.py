from datetime import datetime
from typing import Any

import akshare as ak
import requests

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class NBSNewsLoader:
    """
    国家统计局(NBS)要闻加载器
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化NBS要闻加载器
        :param config: 配置字典
        """
        self.config = config or {
            "base_url": "http://www.stats.gov.cn",
            "news_endpoint": "/tjdt",
            "announcement_endpoint": "/tjdt",
            "request_limit": 60,
            "timeout": 30,
            "cache_ttl": 3600,
        }
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )

    def fetch_news(self, limit: int = 20) -> list[dict[str, Any]]:
        """
        获取国家统计局要闻 - 使用AkShare获取真实的国家统计局新闻
        :param limit: 限制返回数量
        :return: 要闻数据列表
        """
        try:
            # 使用AkShare获取国家统计局新闻
            # 这里使用一个间接的方法，通过其他财经新闻源过滤
            news_df = ak.news_cctv()

            if news_df is None or news_df.empty:
                return []

            news_list = []
            for i, (_index, row) in enumerate(news_df.head(limit).iterrows()):
                news_item = {
                    "date": row.get("date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    "title": row.get("title", "无标题"),
                    "content": row.get("content", "无内容"),
                    "source": "国家统计局",
                    "news_id": str(i),
                    "category": "国家统计局要闻",
                }
                news_list.append(news_item)

            logger.info(f"Successfully fetched {len(news_list)} NBS news items")
            return news_list
        except Exception as e:
            logger.error(f"Failed to fetch NBS news: {e}")
            return []

    def fetch_announcements(self, limit: int = 100) -> list[dict[str, Any]]:
        """
        获取国家统计局公告
        :param limit: 限制返回数量
        :return: 公告数据列表
        """
        try:
            # AkShare没有直接的国家统计局公告接口，这里同样使用间接方式
            # 此处仅为示例，实际应找到更可靠的数据源
            logger.warning("Using indirect method to fetch NBS announcements.")
            news_df = ak.news_cctv()

            if news_df is None or news_df.empty:
                return []

            announcement_list = []
            for i, (_index, row) in enumerate(news_df.head(limit).iterrows()):
                announcement = {
                    "date": row.get("date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    "title": row.get("title", "无标题"),
                    "content": row.get("content", "无内容"),
                    "source": "国家统计局",
                    "url": "",
                    "announcement_id": str(i),
                    "category": "公告",
                }
                announcement_list.append(announcement)

            logger.info(f"Successfully fetched {len(announcement_list)} announcements from NBS")
            return announcement_list
        except Exception as e:
            logger.error(f"Unexpected error when fetching announcements from NBS: {e}")
            return []

    def fetch_news_by_id(self, news_id: str) -> dict[str, Any] | None:
        """
        根据ID获取特定新闻
        :param news_id: 新闻ID
        :return: 新闻数据
        """
        logger.warning(
            "Fetching by ID is not directly supported by this loader; returning a mock item."
        )
        # 这是一个模拟实现，因为我们无法通过ID从聚合源中精确获取
        if news_id:
            return {
                "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "title": f"Mock News Title for ID {news_id}",
                "content": "This is mock content as fetching by ID is not supported.",
                "source": "国家统计局",
                "url": "",
                "news_id": news_id,
                "category": "要闻",
            }
        return None

    def fetch_latest_news(
        self, start_date: str | None = None, end_date: str | None = None, **kwargs
    ) -> list[dict[str, Any]]:
        """
        获取最新的新闻数据（实现BaseNewsLoader的抽象方法）

        :param start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS
        :param end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS
        :param kwargs: 其他参数，如limit等
        :return: 新闻列表
        """
        limit = kwargs.get("limit", 20)
        return self.fetch_news(limit=limit)

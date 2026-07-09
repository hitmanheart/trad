"""新闻数据加载器基类

提供新闻数据加载器的统一接口和基础功能。
所有新闻加载器都应继承此基类以确保接口一致性。
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence

logger = logging.getLogger(__name__)

NewsItem = dict[str, object]
NewsRows = list[NewsItem]


class BaseNewsLoader(ABC):
    """新闻数据加载器基类

    定义了所有新闻加载器必须实现的基础接口。
    提供统一的新闻数据获取方法和标准化的数据格式。
    """

    def __init__(self) -> None:
        """初始化新闻加载器"""
        self.logger = logging.getLogger(self.__class__.__name__)
        self.source_name = "未知来源"
        self.source_weight = 0.5
        self.category = "通用"

    @abstractmethod
    def fetch_news_data(self, **kwargs: object) -> NewsRows:
        """获取新闻数据的抽象方法

        Args:
            **kwargs: 查询参数，可能包括：
                - symbol: 股票代码或关键词
                - days_back: 回溯天数
                - limit: 数据条数限制
                - start_date: 开始日期
                - end_date: 结束日期

        Returns:
            NewsRows: 新闻数据列表，每条新闻包含：
                - date: 发布日期 (str, YYYY-MM-DD HH:MM:SS)
                - title: 新闻标题 (str)
                - content: 新闻内容 (str)
                - source: 新闻来源 (str)
                - source_weight: 来源权重 (float)
                - category: 新闻分类 (str)
                - symbol: 相关股票代码 (str)
                - importance: 重要性评分 (int, 1-5)
                - keywords: 关键词列表 (List[str])

        """

    @abstractmethod
    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        """获取最新新闻数据的抽象方法

        Args:
            start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS
            end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS
            **kwargs: 其他特定于加载器的参数

        Returns:
            NewsRows: 新闻数据列表，格式同fetch_news_data

        """

    def get_source_info(self) -> NewsItem:
        """获取数据源信息

        Returns:
            NewsItem: 包含数据源名称、权重、分类等信息

        """
        return {
            "name": self.source_name,
            "weight": self.source_weight,
            "category": self.category,
            "loader_class": self.__class__.__name__,
        }

    def validate_news_data(self, news_list: Sequence[Mapping[str, object]]) -> NewsRows:
        """验证和标准化新闻数据

        Args:
            news_list: 原始新闻数据列表

        Returns:
            NewsRows: 验证后的新闻数据列表

        """
        validated_news: NewsRows = []

        for news in news_list:
            try:
                # 检查必需字段
                required_fields = ["date", "title", "content", "source"]
                if not all(field in news for field in required_fields):
                    self.logger.warning("新闻数据缺少必需字段: %s", news)
                    continue

                # 标准化数据格式
                standardized_news: NewsItem = {
                    "date": news.get("date", ""),
                    "title": news.get("title", ""),
                    "content": news.get("content", ""),
                    "source": news.get("source", self.source_name),
                    "source_weight": news.get("source_weight", self.source_weight),
                    "category": news.get("category", self.category),
                    "symbol": news.get("symbol", "all"),
                    "importance": news.get("importance", 3),
                    "keywords": news.get("keywords", []),
                }

                validated_news.append(standardized_news)

            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error("验证新闻数据时出错: %s", e)
                continue

        return validated_news

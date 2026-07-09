from abc import ABC, abstractmethod

NewsItem = dict[str, object]
NewsRows = list[NewsItem]


class BaseNewsLoader(ABC):
    """新闻加载器的抽象基类，定义了获取新闻数据的标准接口。"""

    @abstractmethod
    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        """获取最新的新闻数据。

        :param start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS。
        :param end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS。
        :param kwargs: 其他特定于加载器的参数。
        :return: 新闻列表，每条新闻是一个包含 'date', 'title', 'content', 'source' 的字典。
        """

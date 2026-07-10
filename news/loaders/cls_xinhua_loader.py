# G:\gp\trad\news\loaders\cls_xinhua_loader.py

import datetime
import logging
from collections.abc import Iterable, Mapping, Sequence
from typing import Protocol

import feedparser  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
import requests
from bs4 import BeautifulSoup

from news.loaders.base_news_loader import BaseNewsLoader, NewsItem, NewsRows

logger = logging.getLogger(__name__)

RequestParams = dict[str, str | int]


class _FeedTag(Protocol):
    term: str


class _FeedEntry(Protocol):
    title: str
    summary: str
    link: str
    published: str
    tags: Iterable[_FeedTag]


JsonDict = dict[str, object]

CLS_XINHUA_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    requests.RequestException,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_rows(value: object) -> list[JsonDict]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return []
    return [_as_dict(item) for item in value if isinstance(item, Mapping)]


def _str_list_or_none(value: object) -> list[str] | None:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return None
    return [str(item) for item in value]


def _int_or_default(value: object, default: int) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, int)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _date_or_now(value: object) -> datetime.datetime:
    return value if isinstance(value, datetime.datetime) else datetime.datetime.now()


class CLSXinhuaNewsLoader(BaseNewsLoader):
    """财联社和新华社新闻加载器"""

    def __init__(self) -> None:
        super().__init__()
        self.cls_base_url = "https://www.cls.cn"
        self.xinhua_rss_url = "http://www.news.cn/rss/finance.xml"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/91.0.4472.124 Safari/537.36"
                ),
            },
        )

    def fetch_news_data(
        self,
        **kwargs: object,
    ) -> NewsRows:
        """获取财联社和新华社新闻数据
        由于这两个是实时性机构，start_date和end_date参数可能不适用于历史数据查询
        """
        stock_codes = _str_list_or_none(kwargs.get("stock_codes"))
        keywords = _str_list_or_none(kwargs.get("keywords"))
        limit = _int_or_default(kwargs.get("limit", 50), 50)
        _ = (kwargs.get("start_date"), kwargs.get("end_date"))
        news_list: NewsRows = []
        try:
            cls_news = self.fetch_cls_news(stock_codes, keywords, limit // 2)
            news_list.extend(cls_news)
        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取财联社新闻失败: %s", e)

        try:
            xinhua_news = self.fetch_xinhua_news(stock_codes, keywords, limit // 2)
            news_list.extend(xinhua_news)
        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取新华社新闻失败: %s", e)

        # 按日期排序
        news_list.sort(key=lambda x: _date_or_now(x.get("date")), reverse=True)
        return news_list[:limit]

    def fetch_cls_news(
        self,
        stock_codes: list[str] | None = None,
        keywords: list[str] | None = None,
        limit: int = 25,
    ) -> NewsRows:
        """获取财联社新闻"""
        news_list: NewsRows = []
        try:
            _ = stock_codes
            # 构建搜索URL
            search_url = f"{self.cls_base_url}/api/sw"
            params: RequestParams = {
                "app": "CailianpressWeb",
                "os": "web",
                "sv": "7.7.5",
                "sign": "",
                "rn": limit,
                "hasFirstVipArticle": 1,
                "channel": "all",
                "keyword": " ".join(keywords) if keywords else "",
            }

            response = self.session.get(search_url, params=params, timeout=10)
            response.raise_for_status()
            data = _as_dict(response.json())

            if data.get("code") == 0 and "data" in data:
                articles = _as_rows(_as_dict(data.get("data")).get("roll_data", []))
                for article in articles[:limit]:
                    news_item = self._parse_cls_article(article)
                    if news_item and self._filter_by_keywords(news_item, keywords):
                        news_list.append(news_item)

        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取财联社新闻时发生错误: %s", e)

        return news_list

    def fetch_xinhua_news(
        self,
        stock_codes: list[str] | None = None,
        keywords: list[str] | None = None,
        limit: int = 25,
    ) -> NewsRows:
        """获取新华社RSS新闻"""
        news_list: NewsRows = []
        try:
            _ = stock_codes
            feed = feedparser.parse(self.xinhua_rss_url)

            for entry in feed.entries[:limit]:
                news_item = self._parse_xinhua_entry(entry)
                if news_item and self._filter_by_keywords(news_item, keywords):
                    news_list.append(news_item)

        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取新华社新闻时发生错误: %s", e)

        return news_list

    def _parse_cls_article(self, article: Mapping[str, object]) -> NewsItem | None:
        """解析财联社文章"""
        try:
            return {
                "title": article.get("title", ""),
                "content": article.get("content", ""),
                "url": f"{self.cls_base_url}/detail/{article.get('id', '')}",
                "date": self._parse_cls_date(article.get("ctime", "")),
                "source": "财联社",
                "author": article.get("author", ""),
                "tags": article.get("tags", []),
            }
        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("解析财联社文章时发生错误: %s", e)
            return None

    def _parse_xinhua_entry(self, entry: _FeedEntry) -> NewsItem | None:
        """解析新华社RSS条目"""
        try:
            return {
                "title": entry.title,
                "content": self._clean_html(entry.summary),
                "url": entry.link,
                "date": self._parse_rss_date(entry.published),
                "source": "新华社",
                "author": "",
                "tags": [tag.term for tag in getattr(entry, "tags", [])],
            }
        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("解析新华社RSS条目时发生错误: %s", e)
            return None

    def _parse_cls_date(self, date_str: object) -> datetime.datetime:
        """解析财联社日期格式"""
        try:
            if isinstance(date_str, int):
                return datetime.datetime.fromtimestamp(date_str)
            if isinstance(date_str, str):
                # 尝试多种日期格式
                formats = [
                    "%Y-%m-%d %H:%M:%S",
                    "%Y/%m/%d %H:%M:%S",
                    "%Y-%m-%d",
                ]
                for fmt in formats:
                    try:
                        return datetime.datetime.strptime(date_str, fmt)
                    except ValueError:
                        continue
        except (RuntimeError, OSError, TypeError, ValueError, OverflowError) as e:
            logger.error("解析财联社日期时发生错误: %s", e)

        return datetime.datetime.now()

    def _parse_rss_date(self, date_str: str) -> datetime.datetime:
        """解析RSS日期格式"""
        try:
            # RSS通常使用RFC 2822格式
            import email.utils

            timestamp = email.utils.parsedate_to_datetime(date_str)
            return timestamp
        except (RuntimeError, OSError, TypeError, ValueError, OverflowError) as e:
            logger.error("解析RSS日期时发生错误: %s", e)
            return datetime.datetime.now()

    def _clean_html(self, html_content: str) -> str:
        """清理HTML内容"""
        if not html_content:
            return ""

        try:
            soup = BeautifulSoup(html_content, "html.parser")
            return soup.get_text().strip()
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("清理HTML内容时发生错误: %s", e)
            return html_content

    def _filter_by_keywords(self, news_item: Mapping[str, object], keywords: list[str] | None) -> bool:
        """根据关键词过滤新闻"""
        if not keywords:
            return True

        content = f"{news_item.get('title', '')} {news_item.get('content', '')}".lower()
        return any(keyword.lower() in content for keyword in keywords)

    def get_supported_sources(self) -> list[str]:
        """获取支持的新闻源"""
        return ["财联社", "新华社"]

    def validate_config(self) -> bool:
        """验证配置"""
        try:
            # 测试财联社API连接
            response = self.session.get(f"{self.cls_base_url}/api/sw", timeout=5)
            if response.status_code != 200:
                logger.warning("财联社API连接测试失败")
                return False

            # 测试新华社RSS连接
            feed = feedparser.parse(self.xinhua_rss_url)
            if not feed.entries:
                logger.warning("新华社RSS连接测试失败")
                return False

            return True
        except CLS_XINHUA_RECOVERABLE_EXCEPTIONS as e:
            logger.error("配置验证失败: %s", e)
            return False

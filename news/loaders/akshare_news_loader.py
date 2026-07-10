from datetime import datetime

import akshare as ak  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
import pandas as pd

from news.analyzers.news_policy_baseloader import BaseNewsLoader, NewsItem, NewsRows
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

AKSHARE_NEWS_RECOVERABLE_EXCEPTIONS = (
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


class AkShareNewsLoader(BaseNewsLoader):
    """AkShare新闻数据加载器，实现了NewsPolicyBaseLoader接口。"""

    def __init__(self) -> None:
        """初始化AkShare新闻加载器"""

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        """从AkShare获取新闻数据。
        注意：AkShare 的部分新闻接口不支持按日期范围精确查询，
        此方法主要获取近期新闻，并会忽略 start_date 和 end_date。
        :param start_date: 开始日期(被忽略)。
        :param end_date: 结束日期 (被忽略)。
        :param kwargs: 可接受 'symbol' (股票代码, 默认为 'all') 和 'limit' (数量, 默认为 20)。
        :return: 新闻数据列表。
        """
        symbol = str(kwargs.get("symbol", "all"))
        limit = _int_or_default(kwargs.get("limit", 20), 20)
        _ = (start_date, end_date)
        news_list: NewsRows = []
        try:
            if symbol == "all":
                # 获取市场级新闻 - 使用东方财富新闻接口
                try:
                    news_df = ak.stock_news_em(symbol="000001")  # 使用平安银行作为代表获取市场新闻
                    if news_df is None or news_df.empty:
                        logger.warning("东方财富新闻为空")
                        return []
                except AKSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
                    logger.error("获取市场新闻失败: %s", e)
                    return []
            else:
                # 获取个股新闻
                try:
                    news_df = ak.stock_news_em(symbol=symbol)
                    if news_df is None or news_df.empty:
                        logger.warning("股票代码 %s 的东方财富新闻为空", symbol)
                        return []
                except AKSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
                    logger.error("获取个股新闻失败: %s", e)
                    return []

            # 处理数据格式
            for _, row in news_df.head(limit).iterrows():
                # 尝试不同的日期列名
                date_col_candidates = ["datetime", "日期", "pub_time"]
                date_val = None
                for col in date_col_candidates:
                    if col in row and pd.notna(row[col]):
                        try:
                            date_val = pd.to_datetime(row[col]).strftime("%Y-%m-%d %H:%M:%S")
                            break
                        except (ValueError, TypeError):
                            continue
                if date_val is None:
                    date_val = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                # 尝试不同的标题列名
                title_col_candidates = ["title", "标题"]
                title_col = next((col for col in title_col_candidates if col in row), None)

                # 尝试不同的内容列名
                content_col_candidates = ["content", "内容", "digest"]
                content_col = next((col for col in content_col_candidates if col in row), None)

                # 尝试不同的来源列名
                source_col_candidates = ["source", "来源", "media_name"]
                source_col = next((col for col in source_col_candidates if col in row), None)

                news_item: NewsItem = {
                    "date": date_val,
                    "title": row[title_col] if title_col and pd.notna(row[title_col]) else "无标题",
                    "content": row[content_col]
                    if content_col and pd.notna(row[content_col])
                    else "无内容",
                    "source": row[source_col]
                    if source_col and pd.notna(row[source_col])
                    else "AkShare",
                    "symbol": symbol if symbol != "all" else None,
                }
                news_list.append(news_item)

            return news_list

        except AKSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("从AkShare获取新闻数据时出错: %s", e, exc_info=True)
            return []

    def fetch_financial_news(self, symbol: str) -> NewsRows:
        """获取指定股票的财经新闻
        :param symbol: 股票代码
        :return: 财经新闻列表
        """
        try:
            stock_news_df = ak.stock_news_em(symbol=symbol)
            if stock_news_df is None or stock_news_df.empty:
                logger.warning("股票代码 %s 的东方财富新闻为空", symbol)
                return []

            news_list: NewsRows = []
            for _, row in stock_news_df.iterrows():
                news_item: NewsItem = {
                    "date": row["pub_time"]
                    if "pub_time" in row and pd.notna(row["pub_time"])
                    else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "title": row["title"]
                    if "title" in row and pd.notna(row["title"])
                    else "无标题",
                    "content": row["digest"]
                    if "digest" in row and pd.notna(row["digest"])
                    else "无内容",
                    "source": "东方财富",
                    "symbol": symbol,
                }
                news_list.append(news_item)
            return news_list
        except AKSHARE_NEWS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("为股票%s 获取财经新闻时出错: %s", symbol, e, exc_info=True)
            return []

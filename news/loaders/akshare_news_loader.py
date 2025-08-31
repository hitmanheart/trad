from datetime import datetime
from typing import Any, Dict, List, Optional

import akshare as ak

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class AkShareNewsLoader:
    """
    AkShare新闻数据加载器
    """

    def __init__(self):
        """初始化AkShare新闻加载器"""

    def fetch_news_data(
        self, symbol: str = "all", start_date: Optional[str] = None, end_date: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        从AkShare获取新闻数据
        :param symbol: 股票代码或'all'
        :param start_date: 开始日期 (YYYY-MM-DD)
        :param end_date: 结束日期 (YYYY-MM-DD)
        :param limit: 限制返回数量
        :return: 新闻数据列表
        """
        try:
            # 如果没有指定日期，获取最近的数据
            if not end_date:
                end_date = datetime.now().strftime("%Y-%m-%d")
            if not start_date:
                start_date = (datetime.now().replace(year=datetime.now().year - 1)).strftime("%Y-%m-%d")

            # 获取新闻数据
            # 使用AkShare的财经新闻接口
            if symbol == "all":
                # 获取市场级新闻 - 使用新浪财经财经新闻
                try:
                    news_df = ak.news_sina()
                    if news_df is None or news_df.empty:
                        # 如果新浪财经新闻为空，使用个股新闻作为备选
                        news_df = ak.stock_news_em(symbol="000001")
                except Exception as e:
                    logger.warning(f"新浪财经新闻接口失败: {e}, 使用个股新闻作为备选")
                    news_df = ak.stock_news_em(symbol="000001")  # 使用平安银行作为示例
            else:
                # 获取个股新闻
                news_df = ak.stock_news_em(symbol=symbol)

            if news_df is None or news_df.empty:
                logger.warning("No news data returned from AkShare")
                return []

            # 处理数据格式
            news_list = []
            for _, row in news_df.head(limit).iterrows():
                # 尝试不同的日期列名
                date_col = None
                for col in ["date", "datetime", "pub_time", "发布时间"]:
                    if col in row:
                        date_col = col
                        break

                # 尝试不同的标题列名
                title_col = None
                for col in ["title", "标题"]:
                    if col in row:
                        title_col = col
                        break

                # 尝试不同的内容列名
                content_col = None
                for col in ["content", "摘要", "内容"]:
                    if col in row:
                        content_col = col
                        break

                # 尝试不同的来源列名
                source_col = None
                for col in ["source", "src", "来源"]:
                    if col in row:
                        source_col = col
                        break

                news_item = {
                    "date": row[date_col] if date_col else datetime.now().strftime("%Y-%m-%d"),
                    "title": row[title_col] if title_col else "无标题",
                    "content": row[content_col] if content_col else "无内容",
                    "source": row[source_col] if source_col else "AkShare",
                }

                # 如果指定了股票代码，需要进一步筛选
                if symbol != "all":
                    # 这里可以添加股票相关的筛选逻辑
                    pass

                news_list.append(news_item)

            logger.info(f"Successfully fetched {len(news_list)} news items from AkShare")
            return news_list

        except Exception as e:
            logger.error(f"Failed to fetch news data from AkShare: {e}")
            return []

    def fetch_financial_news(
        self, symbol: str, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        获取指定股票的财经新闻
        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 财经新闻列表
        """
        try:
            # 获取股票相关的新闻
            # 使用AkShare的个股新闻接口
            stock_news_df = ak.stock_news_em(symbol=symbol)

            if stock_news_df is None or stock_news_df.empty:
                logger.warning(f"No financial news for {symbol} returned from AkShare")
                return []

            # 处理数据格式
            news_list = []
            for _, row in stock_news_df.iterrows():
                # 尝试不同的日期列名
                date_col = None
                for col in ["date", "datetime", "pub_time", "发布时间"]:
                    if col in row:
                        date_col = col
                        break

                # 尝试不同的标题列名
                title_col = None
                for col in ["title", "标题"]:
                    if col in row:
                        title_col = col
                        break

                # 尝试不同的内容列名
                content_col = None
                for col in ["content", "摘要", "内容"]:
                    if col in row:
                        content_col = col
                        break

                news_item = {
                    "date": row[date_col] if date_col else datetime.now().strftime("%Y-%m-%d"),
                    "title": row[title_col] if title_col else "无标题",
                    "content": row[content_col] if content_col else "无内容",
                    "source": "东方财富",
                    "symbol": symbol,
                }

                news_list.append(news_item)

            logger.info(f"Successfully fetched {len(news_list)} financial news items for {symbol} from AkShare")
            return news_list

        except Exception as e:
            logger.error(f"Failed to fetch financial news for {symbol} from AkShare: {e}")
            return []

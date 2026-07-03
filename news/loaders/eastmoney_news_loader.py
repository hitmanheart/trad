"""东方财富新闻加载器

基于AkShare的stock_news_em接口，获取真实的A股个股新闻数据。
支持按股票代码获取相关新闻，或获取市场整体新闻。
"""

from datetime import datetime
from typing import Any

import akshare as ak  # type: ignore[import-untyped]
import pandas as pd

from news.loaders.base_news_loader import BaseNewsLoader
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

NEWS_LOADER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class EastMoneyNewsLoader(BaseNewsLoader):
    """东方财富新闻加载器
    基于AkShare的stock_news_em接口，获取真实的A股个股新闻数据。
    支持按股票代码获取相关新闻，或获取市场整体新闻。
    """

    def __init__(self) -> None:
        """初始化东方财富新闻加载器"""
        super().__init__()
        self.source_name = "东方财富网"
        self.source_weight = 0.85  # 东方财富作为主流财经媒体权重较高
        self.category = "股票"

    def fetch_news_data(
        self,
        symbol: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        """获取指定股票的新闻数据

        Args:
            symbol: 股票代码，如 "000001"
            start_date: 开始日期，格式 YYYY-MM-DD
            end_date: 结束日期，格式 YYYY-MM-DD
            limit: 获取新闻数量限制
            **kwargs: 其他参数

        Returns:
            List[Dict[str, Any]]: 新闻数据列表

        """
        news_list: list[dict[str, Any]] = []

        try:
            # 使用AkShare获取东方财富新闻数据
            df = ak.stock_news_em(symbol=symbol)

            if df is None or df.empty:
                logger.warning("未获取到股票 %s 的新闻数据", symbol)
                return news_list

            # 限制数据条数
            if limit and len(df) > limit:
                df = df.head(limit)

            # 转换数据格式
            for _, row in df.iterrows():
                try:
                    # 处理发布时间
                    pub_time = row.get("发布时间", "")
                    if pd.isna(pub_time) or pub_time == "":
                        pub_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    else:
                        # 尝试解析时间格式
                        try:
                            if isinstance(pub_time, str):
                                # 处理可能的时间格式
                                if len(pub_time) == 10:  # YYYY-MM-DD
                                    pub_time = f"{pub_time} 00:00:00"
                                elif len(pub_time) == 16:  # YYYY-MM-DD HH:MM
                                    pub_time = f"{pub_time}:00"
                        except (TypeError, ValueError, AttributeError):
                            pub_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    news_item = {
                        "date": pub_time,
                        "title": str(row.get("新闻标题", "")),
                        "content": str(row.get("新闻内容", "")),
                        "source": self.source_name,
                        "source_weight": self.source_weight,
                        "category": self.category,
                        "symbol": symbol,
                        "importance": 3,  # 默认重要性
                        "keywords": [],
                    }

                    news_list.append(news_item)

                except NEWS_LOADER_RECOVERABLE_EXCEPTIONS as e:
                    logger.error("处理新闻数据时出错: %s", e)
                    continue

            logger.info("成功获取 %s 的 %s 条新闻", symbol, len(news_list))

        except NEWS_LOADER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取东方财富新闻失败: %s", e)

        return self.validate_news_data(news_list)

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        """获取最新的新闻数据，实现BaseNewsLoader的抽象方法

        Args:
            start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS
            end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS
            **kwargs: 其他参数，如limit等

        Returns:
            List[Dict[str, Any]]: 新闻列表

        """
        # 默认获取市场整体新闻，使用热门股票代码
        symbol = str(kwargs.get("symbol", "000001"))  # 默认使用平安银行
        limit = int(kwargs.pop("limit", 50))
        kwargs.pop("symbol", None)

        return self.fetch_news_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            **kwargs,
        )

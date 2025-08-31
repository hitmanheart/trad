"""
东方财富网新闻加载器 - 基于真实可用数据源
使用AkShare的stock_news_em接口获取A股相关新闻
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import akshare as ak

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class EastMoneyNewsLoader:
    """
    东方财富网新闻加载器

    基于AkShare的stock_news_em接口，获取真实的A股个股新闻数据。
    支持按股票代码获取相关新闻，或获取市场整体新闻。
    """

    def __init__(self):
        """初始化东方财富新闻加载器"""
        self.source_name = "东方财富网"
        self.source_weight = 0.85  # 东方财富作为主流财经媒体权重

    def fetch_news_data(
        self, symbol: str = "all", start_date: Optional[str] = None, end_date: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        从东方财富获取新闻数据

        Args:
            symbol: 股票代码，如"000001"或"all"获取市场整体新闻
            start_date: 开始日期 (YYYY-MM-DD格式)
            end_date: 结束日期 (YYYY-MM-DD格式)
            limit: 返回新闻数量限制

        Returns:
            标准化的新闻数据列表，包含标题、内容、时间、来源等信息
        """
        try:
            # 设置默认日期范围
            if not end_date:
                end_date = datetime.now().strftime("%Y-%m-%d")
            if not start_date:
                start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

            logger.info(
                f"从{self.source_name}获取新闻: symbol={symbol}, date_range=[{start_date}, {end_date}], limit={limit}"
            )

            news_list = []

            if symbol == "all":
                # 获取市场整体新闻 - 使用平安银行作为代表性股票
                stock_symbol = "000001"
                news_df = ak.stock_news_em(symbol=stock_symbol)

                if news_df is not None and not news_df.empty:
                    # 按时间倒序排序，取最新新闻
                    news_df = news_df.sort_values("发布时间", ascending=False)
                    news_df = news_df.head(limit)

                    for _, row in news_df.iterrows():
                        news_item = {
                            "id": f"em_{hash(row['新闻标题'] + str(row['发布时间']))}",
                            "title": str(row["新闻标题"]).strip(),
                            "content": str(row.get("新闻内容", row["新闻标题"])).strip(),
                            "date": str(row["发布时间"]),
                            "source": self.source_name,
                            "source_weight": self.source_weight,
                            "symbol": "all",
                            "category": "市场新闻",
                            "importance": 3,
                            "url": str(row.get("新闻链接", "")),
                        }
                        news_list.append(news_item)

            else:
                # 获取特定股票的新闻
                news_df = ak.stock_news_em(symbol=symbol)

                if news_df is not None and not news_df.empty:
                    # 按时间倒序排序
                    news_df = news_df.sort_values("发布时间", ascending=False)
                    news_df = news_df.head(limit)

                    for _, row in news_df.iterrows():
                        news_item = {
                            "id": f"em_{symbol}_{hash(row['新闻标题'] + str(row['发布时间']))}",
                            "title": str(row["新闻标题"]).strip(),
                            "content": str(row.get("新闻内容", row["新闻标题"])).strip(),
                            "date": str(row["发布时间"]),
                            "source": self.source_name,
                            "source_weight": self.source_weight,
                            "symbol": symbol,
                            "category": "个股新闻",
                            "importance": 4,  # 个股新闻重要性更高
                            "url": str(row.get("新闻链接", "")),
                        }
                        news_list.append(news_item)

            logger.info(f"成功从{self.source_name}获取{len(news_list)}条新闻")
            return news_list

        except Exception as e:
            logger.error(f"从{self.source_name}获取新闻失败: {e}")
            return []

    def fetch_market_news(self, limit: int = 50) -> List[Dict[str, Any]]:
        """
        获取市场整体新闻的快捷方法

        Args:
            limit: 新闻数量限制

        Returns:
            市场新闻列表
        """
        return self.fetch_news_data(symbol="all", limit=limit)

    def fetch_stock_news(self, symbol: str, limit: int = 20) -> List[Dict[str, Any]]:
        """
        获取特定股票新闻的快捷方法

        Args:
            symbol: 股票代码
            limit: 新闻数量限制

        Returns:
            个股新闻列表
        """
        return self.fetch_news_data(symbol=symbol, limit=limit)

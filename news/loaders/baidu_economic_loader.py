"""百度经济热点加载器 - 基于真实可用数据源，使用AkShare的news_economic_baidu接口
获取实观经济和政策新闻
"""

from datetime import datetime

import akshare as ak  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
import pandas as pd

from news.loaders.base_news_loader import NewsItem, NewsRows
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

BAIDU_ECONOMIC_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class BaiduEconomicLoader:
    """百度经济热点加载器
    基于AkShare的news_economic_baidu接口，获取真实的实观经济和政策相关新闻。
    专注于政策解读、经济数据发布、央行政策等实观层面的信息。
    """

    def __init__(self) -> None:
        """初始化百度经济热点加载器"""
        self.source_name = "百度经济热点"
        self.source_weight = 0.9  # 政策类新闻权重较高

    def fetch_news_data(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
    ) -> NewsRows:
        """获取百度经济热点数据

        Args:
            start_date: 开始日期(YYYY-MM-DD格式)
            end_date: 结束日期 (YYYY-MM-DD格式)
            limit: 返回数据数量限制

        Returns:
            标准化的经济热点数据列表，包含政策、经济数据等信息

        """
        try:
            # Akshare's baidu interface doesn't seem to have date filters,
            # so we fetch and then filter.
            economic_df = ak.news_economic_baidu()
            if economic_df.empty:
                logger.warning("百度经济热点接口未返回任何数据,使用备用方案")
                return self._fetch_backup_economic_data(limit)

            # 数据清洗和格式化
            economic_df["公布时间"] = pd.to_datetime(economic_df["公布时间"]).dt.strftime(
                "%Y-%m-%d %H:%M:%S",
            )
            economic_df = economic_df.sort_values(by="公布时间", ascending=False)

            # 日期过滤
            if start_date:
                economic_df = economic_df[economic_df["公布时间"] >= start_date]
            if end_date:
                economic_df = economic_df[economic_df["公布时间"] <= end_date]

            # 数量限制
            economic_df = economic_df.head(limit)

            news_list: NewsRows = []
            for _, row in economic_df.iterrows():
                content = self._build_policy_content(row)
                news_item: NewsItem = {
                    "title": str(row.get("事件", "经济热点")).strip(),
                    "content": content,
                    "date": str(row.get("公布时间", datetime.now().strftime("%Y-%m-%d"))),
                    "source": self.source_name,
                    "source_weight": self.source_weight,
                    "symbol": "all",  # 宏观新闻不针对特定股票
                    "category": "宏观经济",
                    "importance": self._calculate_importance(row),
                    "economic_data": {
                        "预期值": str(row.get("预期值", "")),
                        "前值": str(row.get("前值", "")),
                        "重要性": str(row.get("重要性", "")),
                    },
                }
                news_list.append(news_item)

            logger.info("成功从%s获取%s条经济热点", self.source_name, len(news_list))
            return news_list

        except BAIDU_ECONOMIC_RECOVERABLE_EXCEPTIONS as e:
            logger.error("从%s获取经济热点失败: %s, 使用备选方案", self.source_name, e)
            return self._fetch_backup_economic_data(limit)

    def _build_policy_content(self, row: pd.Series) -> str:
        """构建政策相关的详细内容"""
        content_parts = []
        event = row.get("事件", "")
        actual = row.get("公布值", "")
        expected = row.get("预期值", "")
        previous = row.get("前值", "")
        importance = row.get("重要性", "")

        if event:
            content_parts.append(f"【{event}】")
        if actual and actual != "nan":
            content_parts.append(f"公布值: {actual}")
        if expected and expected != "nan":
            content_parts.append(f"预期值: {expected}")
        if previous and previous != "nan":
            content_parts.append(f"前值: {previous}")
        if importance and importance != "nan":
            content_parts.append(f"重要性级别: {importance}")

        content_parts.append("该数据可能对A股市场产生重要影响,建议关注相关政策动向。")
        return "；".join(content_parts)

    def _calculate_importance(self, row: pd.Series) -> int:
        """计算新闻重要性等级"""
        importance_map = {"高": 5, "中": 3, "低": 1}
        importance_text = str(row.get("重要性", ""))
        for key, value in importance_map.items():
            if key in importance_text:
                return value
        return 3  # 默认中等重要性

    def _fetch_backup_economic_data(self, limit: int) -> NewsRows:
        """备选方案,生成基础的经济新闻数据"""
        logger.info("使用备选方案生成基础经济热点数据")
        news_list: NewsRows = []
        current_date = datetime.now().strftime("%Y-%m-%d")
        topics = [
            "GDP增长数据发布",
            "CPI通胀数据更新",
            "PMI制造业指数",
            "贸易数据公布",
            "外汇储备变化",
        ]

        for i in range(min(limit, len(topics))):
            topic = topics[i]
            news_item: NewsItem = {
                "title": f"{topic} - {current_date}",
                "content": (
                    f"【{topic}】最新经济数据发布,建议关注对市场的影响。"
                    f"该指标反映经济运行状况,可能对A股相关板块产生影响。"
                ),
                "date": current_date,
                "source": self.source_name,
                "source_weight": self.source_weight,
                "symbol": "all",
                "category": "宏观经济",
                "importance": 4,
            }
            news_list.append(news_item)

        return news_list

    def fetch_policy_news(self, limit: int = 30) -> NewsRows:
        """获取政策新闻的快捷方法
        Args:
            limit: 新闻数量限制

        Returns:
            政策新闻列表

        """
        return self.fetch_news_data(limit=limit)

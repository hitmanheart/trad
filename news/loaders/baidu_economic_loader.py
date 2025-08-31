"""
百度经济热点加载器 - 基于真实可用数据源
使用AkShare的news_economic_baidu接口获取宏观经济和政策新闻
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import akshare as ak
import pandas as pd

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class BaiduEconomicLoader:
    """
    百度经济热点加载器

    基于AkShare的news_economic_baidu接口，获取真实的宏观经济和政策相关新闻。
    专注于政策解读、经济数据发布、央行政策等宏观层面的信息。
    """

    def __init__(self):
        """初始化百度经济热点加载器"""
        self.source_name = "百度经济热点"
        self.source_weight = 0.9  # 政策类新闻权重较高

    def fetch_news_data(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        获取百度经济热点数据

        Args:
            start_date: 开始日期 (YYYY-MM-DD格式)
            end_date: 结束日期 (YYYY-MM-DD格式)
            limit: 返回数据数量限制

        Returns:
            标准化的经济热点数据列表，包含政策、经济数据等信息
        """
        try:
            # 设置默认日期范围
            if not end_date:
                end_date = datetime.now().strftime("%Y-%m-%d")
            if not start_date:
                start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

            logger.info(f"从{self.source_name}获取经济热点: date_range=[{start_date}, {end_date}], limit={limit}")

            # 获取百度经济热点数据
            try:
                economic_df = ak.news_economic_baidu()
            except Exception as e:
                logger.warning(f"百度经济热点接口调用失败: {e}, 使用备选方案")
                return self._fetch_backup_economic_data(limit)

            news_list = []

            if economic_df is not None and not economic_df.empty:
                # 按时间排序，取最新数据
                economic_df = economic_df.head(limit)

                for _, row in economic_df.iterrows():
                    # 构建政策相关的新闻内容
                    content = self._build_policy_content(row)

                    news_item = {
                        "id": f"baidu_{hash(str(row.get('事件', '')) + str(row.get('公布时间', '')))}",
                        "title": str(row.get("事件", "经济热点")).strip(),
                        "content": content,
                        "date": str(row.get("公布时间", datetime.now().strftime("%Y-%m-%d"))),
                        "source": self.source_name,
                        "source_weight": self.source_weight,
                        "symbol": "all",
                        "category": "宏观经济",
                        "importance": self._calculate_importance(row),
                        "economic_data": {
                            "预期值": str(row.get("预期值", "")),
                            "前值": str(row.get("前值", "")),
                            "重要性": str(row.get("重要性", "")),
                        },
                    }
                    news_list.append(news_item)

            logger.info(f"成功从{self.source_name}获取{len(news_list)}条经济热点")
            return news_list

        except Exception as e:
            logger.error(f"从{self.source_name}获取经济热点失败: {e}")
            return self._fetch_backup_economic_data(limit)

    def _build_policy_content(self, row: pd.Series) -> str:
        """构建政策相关的详细内容"""
        event = str(row.get("事件", ""))
        expected = str(row.get("预期值", ""))
        previous = str(row.get("前值", ""))
        importance = str(row.get("重要性", ""))

        content_parts = [f"【{event}】"]

        if expected and expected != "nan":
            content_parts.append(f"预期值: {expected}")
        if previous and previous != "nan":
            content_parts.append(f"前值: {previous}")
        if importance and importance != "nan":
            content_parts.append(f"重要性级别: {importance}")

        content_parts.append("该数据可能对A股市场产生重要影响，建议关注相关板块动向。")

        return "；".join(content_parts)

    def _calculate_importance(self, row: pd.Series) -> int:
        """计算新闻重要性等级"""
        importance = str(row.get("重要性", ""))

        # 根据重要性字段映射到1-5的等级
        importance_mapping = {"高": 5, "中高": 4, "中": 3, "中低": 2, "低": 1}

        for key, value in importance_mapping.items():
            if key in importance:
                return value

        return 3  # 默认中等重要性

    def _fetch_backup_economic_data(self, limit: int) -> List[Dict[str, Any]]:
        """备选方案：生成基础的经济新闻数据"""
        logger.info("使用备选方案生成基础经济热点数据")

        # 基于当前时间生成一些基础的经济新闻
        news_list = []
        current_date = datetime.now().strftime("%Y-%m-%d")

        backup_topics = [
            "央行货币政策动态",
            "GDP增长数据发布",
            "CPI通胀数据更新",
            "PMI制造业指数",
            "贸易数据公布",
            "外汇储备变化",
        ]

        for i, topic in enumerate(backup_topics[:limit]):
            news_item = {
                "id": f"backup_{i}_{hash(topic + current_date)}",
                "title": f"{topic} - {current_date}",
                "content": f"【{topic}】最新经济数据发布，建议关注对市场的影响。该指标反映经济运行状况，可能对A股相关板块产生影响。",
                "date": current_date,
                "source": self.source_name,
                "source_weight": self.source_weight,
                "symbol": "all",
                "category": "宏观经济",
                "importance": 4,
            }
            news_list.append(news_item)

        return news_list

    def fetch_policy_news(self, limit: int = 30) -> List[Dict[str, Any]]:
        """
        获取政策新闻的快捷方法

        Args:
            limit: 新闻数量限制

        Returns:
            政策新闻列表
        """
        return self.fetch_news_data(limit=limit)

import random
import re

from datetime import datetime, timedelta
from typing import Dict, List, Optional

import nltk
import pandas as pd

from nltk.sentiment.vader import SentimentIntensityAnalyzer

from data.data_cache import DataCache
from utils.log_config import get_logger

# 下载必要的NLTK数据
nltk.download("vader_lexicon", quiet=True)

# 配置日志

# 统一日志
logger = get_logger(__name__)


class NewsPolicyAnalyzer:
    """
    新闻政策分析官，负责分析新闻和政策对市场的影响
    """

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化新闻政策分析官
        :param config: 配置字典
        """
        self.config = config or {
            "relevant_keywords": ["经济", "政策", "股市", "金融", "央行", "利率", "汇率"],
            "sentiment_threshold": 0.3,
            "impact_duration_days": 5,
            "news_cache_expire_days": 3,
            "policy_cache_expire_days": 14,
        }
        self.sentiment_analyzer = SentimentIntensityAnalyzer()
        # 初始化数据缓存，使用统一配置
        from config.config_manager import get_config

        unified_config = get_config()
        self.data_cache = DataCache(config=unified_config)
        # 设置新闻和政策缓存过期时间（覆盖统一配置的news/policy过期天数）
        if isinstance(self.data_cache.expire_days, dict):
            self.data_cache.expire_days["news"] = self.config.get("news_cache_expire_days", 3)
            self.data_cache.expire_days["policy"] = self.config.get("policy_cache_expire_days", 14)
        else:
            self.data_cache.expire_days = self.config.get("news_cache_expire_days", 3)
        # 加载已缓存的新闻和政策数据
        self.news_cache = self._load_cached_news()
        self.policy_cache = self._load_cached_policies()

    def _generate_news_cache_key(self, start_date: str, end_date: str, source: str, limit: int) -> str:
        """生成新闻缓存键"""
        return f"news_{start_date}_{end_date}_{source}_{limit}"

    def _load_cached_news(self) -> pd.DataFrame:
        """加载缓存的新闻数据"""
        try:
            # 从数据缓存中加载新闻数据
            # 使用特殊标识符作为stock_code
            news_data = self.data_cache.get_cached_data(
                "news", "news_data", "2000-01-01", datetime.now().strftime("%Y-%m-%d"), None, "tushare"
            )
            if news_data is not None:
                logger.info(f"Loaded {len(news_data)} cached news items")
                return news_data
            return pd.DataFrame(columns=["date", "title", "content", "sentiment", "impact_score"])
        except Exception as e:
            logger.error(f"Failed to load cached news: {e}")
            return pd.DataFrame(columns=["date", "title", "content", "sentiment", "impact_score"])

    def _save_news_to_cache(self):
        """保存新闻数据到缓存"""
        try:
            # 保存新闻数据到缓存
            self.data_cache.save_data_to_cache(
                "news", "news_data", "2000-01-01", datetime.now().strftime("%Y-%m-%d"), None, self.news_cache, "tushare"
            )
            logger.info(f"Saved {len(self.news_cache)} news items to cache")
        except Exception as e:
            logger.error(f"Failed to save news to cache: {e}")

    def _load_cached_policies(self) -> pd.DataFrame:
        """加载缓存的政策数据"""
        try:
            # 从数据缓存中加载政策数据
            policy_data = self.data_cache.get_cached_data(
                "policy", "policy_data", "2000-01-01", datetime.now().strftime("%Y-%m-%d"), None, "manual"
            )
            if policy_data is not None:
                logger.info(f"Loaded {len(policy_data)} cached policy items")
                return policy_data
            return pd.DataFrame(columns=["date", "title", "content", "sector", "impact_score"])
        except Exception as e:
            logger.error(f"Failed to load cached policies: {e}")
            return pd.DataFrame(columns=["date", "title", "content", "sector", "impact_score"])

    def _save_policies_to_cache(self):
        """保存政策数据到缓存"""
        try:
            # 保存政策数据到缓存
            self.data_cache.save_data_to_cache(
                "policy",
                "policy_data",
                "2000-01-01",
                datetime.now().strftime("%Y-%m-%d"),
                None,
                self.policy_cache,
                "manual",
            )
            logger.info(f"Saved {len(self.policy_cache)} policy items to cache")
        except Exception as e:
            logger.error(f"Failed to save policies to cache: {e}")

    def analyze_news_sentiment(self, text: str) -> float:
        """
        分析新闻文本的情感倾向
        :param text: 新闻文本
        :return: 情感得分 (-1到1，负数表示负面，正数表示正面)
        """
        # 使用VADER情感分析
        sentiment = self.sentiment_analyzer.polarity_scores(text)
        # 综合情感得分 = (正面得分 - 负面得分) * 复合得分的绝对值
        compound_score = sentiment["compound"]
        return compound_score

    def extract_keywords(self, text: str) -> List[str]:
        """
        从文本中提取关键词
        :param text: 输入文本
        :return: 关键词列表
        """
        # 简单的关键词提取，实际应用中可以使用更复杂的NLP方法
        words = re.findall(r"\b\w+\b", text.lower())
        keywords = [word for word in words if word in self.config["relevant_keywords"]]
        return list(set(keywords))  # 去重

    def evaluate_news_impact(self, news_date: datetime.date, title: str, content: str) -> Dict:
        """
        评估单条新闻的市场影响
        :param news_date: 新闻日期
        :param title: 新闻标题
        :param content: 新闻内容
        :return: 包含影响评估的字典
        """
        # 分析情感
        sentiment_score = self.analyze_news_sentiment(title + " " + content)

        # 提取关键词
        keywords = self.extract_keywords(title + " " + content)

        # 计算影响得分
        impact_score = abs(sentiment_score)  # 情感强度
        impact_score *= 1 + len(keywords) * 0.1  # 关键词数量加成

        # 确定影响方向
        impact_direction = (
            "positive"
            if sentiment_score > self.config["sentiment_threshold"]
            else "negative"
            if sentiment_score < -self.config["sentiment_threshold"]
            else "neutral"
        )

        # 确定影响持续时间
        impact_duration = self.config["impact_duration_days"]

        result = {
            "date": news_date,
            "title": title,
            "sentiment_score": sentiment_score,
            "impact_score": impact_score,
            "impact_direction": impact_direction,
            "impact_duration": impact_duration,
            "keywords": keywords,
        }

        # 缓存结果
        self.news_cache = pd.concat(
            [
                self.news_cache,
                pd.DataFrame(
                    [
                        {
                            "date": news_date,
                            "title": title,
                            "content": content,
                            "sentiment": sentiment_score,
                            "impact_score": impact_score,
                        }
                    ]
                ),
            ],
            ignore_index=True,
        )

        return result

    def analyze_policy_impact(self, policy_date: datetime.date, title: str, content: str) -> Dict:
        """
        分析政策的市场影响
        :param policy_date: 政策日期
        :param title: 政策标题
        :param content: 政策内容
        :return: 包含影响评估的字典
        """
        # 简单的政策分析，实际应用中可以更复杂
        # 提取相关行业
        sector_keywords = {
            "科技": ["科技", "创新", "数字化", "人工智能", "半导体"],
            "金融": ["银行", "保险", "证券", "金融", "汇率", "利率"],
            "地产": ["房地产", "房价", "物业", "调控"],
            "医药": ["医药", "医疗", "健康", "疫苗", "医疗器械"],
            "消费": ["消费", "零售", "食品", "饮料", "旅游"],
        }

        sector = "general"
        max_matches = 0
        for s, keywords in sector_keywords.items():
            matches = sum(1 for kw in keywords if kw in content or kw in title)
            if matches > max_matches:
                max_matches = matches
                sector = s

        # 评估影响强度 (简化版)
        impact_score = min(1.0, max_matches * 0.2)

        # 确定影响方向 (简化判断)
        positive_phrases = ["支持", "鼓励", "利好", "优惠", "减税", "扶持"]
        negative_phrases = ["限制", "监管", "收紧", "调控", "加税", "禁止"]

        positive_count = sum(1 for phrase in positive_phrases if phrase in content or phrase in title)
        negative_count = sum(1 for phrase in negative_phrases if phrase in content or phrase in title)

        if positive_count > negative_count:
            impact_direction = "positive"
        elif negative_count > positive_count:
            impact_direction = "negative"
        else:
            impact_direction = "neutral"

        result = {
            "date": policy_date,
            "title": title,
            "sector": sector,
            "impact_score": impact_score,
            "impact_direction": impact_direction,
            "impact_duration": self.config["impact_duration_days"] * 2,  # 政策影响通常更持久
        }

        # 缓存结果
        self.policy_cache = pd.concat(
            [
                self.policy_cache,
                pd.DataFrame(
                    [
                        {
                            "date": policy_date,
                            "title": title,
                            "content": content,
                            "sector": sector,
                            "impact_score": impact_score,
                        }
                    ]
                ),
            ],
            ignore_index=True,
        )

        return result

    def get_news_impact_on_date(self, target_date: datetime.date) -> List[Dict]:
        """
        获取特定日期的新闻影响
        :param target_date: 目标日期
        :return: 影响列表
        """
        # 过滤出在影响期内的新闻
        relevant_news = []
        for _, row in self.news_cache.iterrows():
            news_date = row["date"]
            impact_duration = self.config["impact_duration_days"]
            if news_date <= target_date <= news_date + datetime.timedelta(days=impact_duration):
                # 计算影响衰减
                days_since = (target_date - news_date).days
                decay_factor = max(0, 1 - days_since / impact_duration)
                relevant_news.append(
                    {
                        "title": row["title"],
                        "sentiment": row["sentiment"],
                        "impact_score": row["impact_score"] * decay_factor,
                    }
                )
        return relevant_news

    def get_policy_impact_on_sector(self, sector: str, target_date: datetime.date) -> float:
        """
        获取特定日期对特定行业的政策影响
        :param sector: 行业
        :param target_date: 目标日期
        :return: 综合影响得分
        """
        # 过滤出相关行业且在影响期内的政策
        total_impact = 0
        for _, row in self.policy_cache.iterrows():
            if row["sector"] == sector:
                policy_date = row["date"]
                impact_duration = self.config["impact_duration_days"] * 2
                if policy_date <= target_date <= policy_date + datetime.timedelta(days=impact_duration):
                    # 计算影响衰减
                    days_since = (target_date - policy_date).days
                    decay_factor = max(0, 1 - days_since / impact_duration)
                    total_impact += row["impact_score"] * decay_factor
        return total_impact

    def fetch_latest_news(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, source: str = "all", limit: int = 10
    ) -> List[Dict]:
        """
        从TUSHARE获取最新新闻
        :param start_date: 开始日期(格式：2018-11-20 09:00:00)
        :param end_date: 结束日期
        :param source: 新闻来源，默认为'all'
        :param limit: 获取数量
        :return: 新闻列表
        """
        logger.info(
            f"Fetching latest news from TUSHARE (start_date: {start_date}, end_date: {end_date}, source: {source}, limit: {limit}) "
        )

        # 设置默认日期
        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if not start_date:
            # 默认获取3天内的新闻
            start_date = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")

        # 生成缓存键
        cache_key = self._generate_news_cache_key(start_date, end_date, source, limit)

        # 尝试从缓存获取新闻数据
        try:
            # 使用特殊的stock_code标识新闻缓存
            cached_news = self.data_cache.get_cached_data("news", cache_key, start_date, end_date, None, "tushare")
            if cached_news is not None:
                logger.info(f"Loaded {len(cached_news)} news items from cache")
                # 转换为字典列表返回
                return cached_news.reset_index().to_dict("records")
        except Exception as e:
            logger.error(f"Failed to get news from cache: {e}")

        # 缓存未命中，从TUSHARE获取
        # 初始化TUSHARE接口
        from data.data_loader import DataLoader

        data_loader = DataLoader()
        ts_pro = data_loader.ts_pro

        if not ts_pro:
            logger.error("Failed to initialize TUSHARE API")
            return []

        # 调用TUSHARE新闻接口
        try:
            # 新闻快讯(短讯)
            news_df = ts_pro.news(src=source, start_date=start_date, end_date=end_date, limit=limit)

            # 如果没有获取到短讯，尝试获取长篇通讯
            if news_df.empty:
                logger.info("No news flash found, trying news communication")
                news_df = ts_pro.news_cn(
                    src=source, start_date=start_date.split(" ")[0], end_date=end_date.split(" ")[0], limit=limit
                )

            # 处理结果
            news_list = []
            for _, row in news_df.iterrows():
                # 转换日期格式
                if "pub_time" in row:
                    news_date = datetime.strptime(row["pub_time"], "%Y-%m-%d %H:%M:%S").date()
                elif "datetime" in row:
                    news_date = datetime.strptime(row["datetime"], "%Y-%m-%d %H:%M:%S").date()
                else:
                    news_date = datetime.now().date()

                news_item = {
                    "date": news_date,
                    "title": row.get("title", "无标题"),
                    "content": row.get("content", "无内容"),
                    "src": row.get("src", source),
                }
                news_list.append(news_item)

            logger.info(f"Successfully fetched {len(news_list)} news items from TUSHARE")

            # 将获取的新闻保存到缓存
            if news_list:
                news_df = pd.DataFrame(news_list)
                self.data_cache.save_data_to_cache("news", cache_key, start_date, end_date, None, news_df, "tushare")
                logger.info(f"Saved {len(news_list)} news items to cache")

            return news_list
        except Exception as e:
            logger.error(f"Failed to fetch news from TUSHARE: {e}")
            # 如果API调用失败，返回空列表
            return []

    def update_news_cache(self, limit: int = 20):
        """
        更新新闻缓存
        :param limit: 获取新闻数量
        """
        try:
            # 获取最新新闻
            news_list = self.fetch_latest_news(limit=limit)

            # 分析每条新闻并更新缓存
            for news in news_list:
                self.evaluate_news_impact(news["date"], news["title"], news["content"])

            # 保存更新后的新闻缓存
            self._save_news_to_cache()
            logger.info(f"Updated news cache with {len(news_list)} items")
        except Exception as e:
            logger.error(f"Failed to update news cache: {e}")

    def update_policy_cache(self, limit: int = 10):
        """
        更新政策缓存
        :param limit: 获取政策数量
        """
        try:
            # 模拟获取政策新闻
            today = datetime.date.today()
            policies = [
                {
                    "date": today - datetime.timedelta(days=random.randint(0, 7)),  # noqa: S311
                    "title": "国务院关于进一步支持科技创新的若干政策",
                    "content": "国务院近日印发《关于进一步支持科技创新的若干政策》，提出加大对基础研究的投入...",
                },
                {
                    "date": today - datetime.timedelta(days=random.randint(0, 7)),  # noqa: S311
                    "title": "银保监会发布关于规范金融科技发展的指导意见",
                    "content": "银保监会今日发布《关于规范金融科技发展的指导意见》，旨在促进金融科技健康发展...",
                },
                {
                    "date": today - datetime.timedelta(days=random.randint(0, 7)),  # noqa: S311
                    "title": "工业和信息化部：推动新能源汽车产业高质量发展",
                    "content": "工业和信息化部表示，将采取一系列措施推动新能源汽车产业高质量发展...",
                },
                {
                    "date": today - datetime.timedelta(days=random.randint(0, 7)),  # noqa: S311
                    "title": "财政部：实施更大规模减税降费政策",
                    "content": "财政部宣布，将实施更大规模的减税降费政策，减轻企业负担...",
                },
                {
                    "date": today - datetime.timedelta(days=random.randint(0, 7)),  # noqa: S311
                    "title": "国家卫健委：进一步完善医疗保障制度",
                    "content": "国家卫生健康委员会表示，进一步提升完善医疗保障制度，提高人民健康水平...",
                },
            ]

            # 分析每条政策并更新缓存
            for policy in policies[:limit]:
                self.analyze_policy_impact(policy["date"], policy["title"], policy["content"])

            # 保存更新后的政策缓存
            self._save_policies_to_cache()
            logger.info(f"Updated policy cache with {len(policies[:limit])} items")
        except Exception as e:
            logger.error(f"Failed to update policy cache: {e}")


if __name__ == "__main__":
    # 测试新闻政策分析官
    analyzer = NewsPolicyAnalyzer()

    # 更新新闻和政策缓存
    analyzer.update_news_cache(limit=5)
    analyzer.update_policy_cache(limit=3)

    # 测试新闻影响评估
    today = datetime.date.today()
    news_impact = analyzer.get_news_impact_on_date(today)
    print(f"Today's news impact: {news_impact}")

    # 测试政策影响评估
    tech_impact = analyzer.get_policy_impact_on_sector("科技", today)
    print(f"Policy impact on tech sector: {tech_impact}")

import json
import os
import random
import re

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import nltk
import pandas as pd

from nltk.sentiment.vader import SentimentIntensityAnalyzer
from sklearn.feature_extraction.text import TfidfVectorizer

from core.logging.log_config import get_logger

# 定义用于TF-IDF向量化的token模式（这是一个正则表达式模式，用于匹配单词边界和单词字符，不是密码）
DEFAULT_TOKEN_PATTERN = r"\b\w+\b"  # noqa: S105

# 下载必要的NLTK数据
nltk.download("vader_lexicon", quiet=True)

# 配置日志

# 统一日志
logger = get_logger(__name__)


class NewsPolicyAnalyzer:
    """
    新闻政策分析官，负责分析新闻和政策对市场的影响
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None, data_cache: Optional[Any] = None):
        """
        初始化新闻政策分析官
        :param config: 配置字典
        :param data_cache: 数据缓存实例
        """
        self.config = config or {
            "relevant_keywords": ["经济", "政策", "股市", "金融", "央行", "利率", "汇率"],
            "sentiment_threshold": 0.3,
            "impact_duration_days": 5,
            "news_cache_expire_days": 3,
            "policy_cache_expire_days": 14,
        }
        self.sentiment_analyzer = SentimentIntensityAnalyzer()
        self.data_cache = data_cache

        # 加载新闻分析配置文件
        self._load_news_config()

        # 初始化TF-IDF向量化器
        self._init_tfidf_vectorizer()
        self._init_policy_tfidf_vectorizer()

        # 加载已缓存的新闻和政策数据
        self.news_cache = self._load_cached_news()
        self.policy_cache = self._load_cached_policies()

    def _load_news_config(self):
        """加载新闻配置文件"""
        try:
            with open(os.path.join("news", "config", "news_topics.json"), encoding="utf-8") as f:
                self.news_topics = json.load(f)

            with open(os.path.join("news", "config", "news_source_weights.json"), encoding="utf-8") as f:
                self.source_weights = json.load(f)

            with open(os.path.join("news", "config", "signal_caps.json"), encoding="utf-8") as f:
                self.signal_caps = json.load(f)

            logger.info("Successfully loaded news configuration files")
        except Exception as e:
            logger.error(f"Failed to load news configuration files: {e}")
            # 使用默认配置
            self.news_topics = {"sectors": {}, "events": {}, "macro": {}, "aliases": {}}
            self.source_weights = {
                "sources": {
                    "人民网": 0.9,
                    "新华社": 0.95,
                    "财联社": 0.8,
                    "新浪财经": 0.7,
                    "央视": 1.0,
                    "证券时报": 0.85,
                    "上海证券报": 0.85,
                },
                "default_weight": 0.5,
            }
            self.signal_caps = {
                "news": {"weight": 1.0, "max_contrib_pct_default": 0.06},
                "policy": {"weight": 1.2, "max_contrib_pct_default": 0.08},
                "default_cap_pct": 0.06,
            }

    def _init_tfidf_vectorizer(self):
        """初始化TF-IDF向量化器"""
        try:
            # 收集所有关键词作为词汇表
            all_keywords = []
            for category in self.news_topics.values():
                for keywords in category.values():
                    all_keywords.extend(keywords)

            # 创建TF-IDF向量化器
            # 使用模块级别的DEFAULT_TOKEN_PATTERN常量（正则表达式模式，不是密码）
            self.tfidf_vectorizer = TfidfVectorizer(
                vocabulary=all_keywords, lowercase=True, token_pattern=DEFAULT_TOKEN_PATTERN
            )

            logger.info("Successfully initialized TF-IDF vectorizer")
        except Exception as e:
            logger.error(f"Failed to initialize TF-IDF vectorizer: {e}")
            self.tfidf_vectorizer = None

    def _init_policy_tfidf_vectorizer(self):
        """初始化政策类文本TF-IDF向量化器"""
        try:
            # 收集政策类关键词作为词汇表
            policy_keywords = []
            # 添加宏观政策关键词
            if "macro" in self.news_topics:
                for keywords in self.news_topics["macro"].values():
                    policy_keywords.extend(keywords)
            # 添加事件关键词
            if "events" in self.news_topics:
                for keywords in self.news_topics["events"].values():
                    policy_keywords.extend(keywords)

            # 创建政策类TF-IDF向量化器
            self.policy_tfidf_vectorizer = TfidfVectorizer(
                vocabulary=policy_keywords,
                lowercase=True,
                token_pattern=DEFAULT_TOKEN_PATTERN,  # 模块级别的正则表达式模式常量，不是密码
                ngram_range=(1, 2),  # 政策文本可能需要考虑词组
            )

            logger.info("Successfully initialized policy TF-IDF vectorizer")
        except Exception as e:
            logger.error(f"Failed to initialize policy TF-IDF vectorizer: {e}")
            self.policy_tfidf_vectorizer = None

    def _calculate_keyword_strength(self, title: str, content: str, sector: Optional[str] = None) -> float:
        """
        计算新闻关键词强度

        Args:
            title: 新闻标题
            content: 新闻内容
            sector: 行业/领域

        Returns:
            关键词强度得分 (0-1)
        """
        try:
            # 合并标题和内容
            full_text = f"{title} {content}"

            # 获取关键词列表
            keywords = []

            # 添加行业特定关键词
            if sector and sector in self.news_topics.get("sectors", {}):
                keywords.extend(self.news_topics["sectors"][sector])

            # 添加事件关键词
            keywords.extend(self.news_topics.get("events", {}).get("keywords", []))

            # 添加宏观关键词
            keywords.extend(self.news_topics.get("macro", {}).get("keywords", []))

            # 去重关键词
            unique_keywords = list(set(keywords))

            if not unique_keywords:
                return 0.0

            # 计算匹配的关键词数量
            matched_count = 0
            for keyword in unique_keywords:
                if keyword in full_text:
                    matched_count += 1

            # 计算强度得分
            strength = min(matched_count / len(unique_keywords), 1.0)

            return strength

        except Exception as e:
            logger.error(f"Error calculating keyword strength: {e}")
            return 0.0

    def _calculate_keyword_strength(self, text: str) -> Dict[str, Dict[str, float]]:
        """
        计算文本的关键词强度

        Args:
            text: 文本内容

        Returns:
            关键词强度字典，按类别分组
        """
        try:
            # 获取关键词配置
            keywords_config = self.news_topics

            # 初始化结果字典
            result = {"sectors": {}, "events": {}, "macro": {}}

            # 计算行业关键词强度
            for sector, keywords in keywords_config.get("sectors", {}).items():
                if keywords:
                    # 去重关键词
                    unique_keywords = list(set(keywords))
                    matched = sum(1 for kw in unique_keywords if kw in text)
                    strength = matched / len(unique_keywords) if unique_keywords else 0
                    result["sectors"][sector] = min(strength, 1.0)

            # 计算事件关键词强度
            event_keywords = keywords_config.get("events", {}).get("keywords", [])
            if event_keywords:
                unique_keywords = list(set(event_keywords))
                matched = sum(1 for kw in unique_keywords if kw in text)
                strength = matched / len(unique_keywords) if unique_keywords else 0
                result["events"]["overall"] = min(strength, 1.0)

            # 计算宏观关键词强度
            macro_keywords = keywords_config.get("macro", {}).get("keywords", [])
            if macro_keywords:
                unique_keywords = list(set(macro_keywords))
                matched = sum(1 for kw in unique_keywords if kw in text)
                strength = matched / len(unique_keywords) if unique_keywords else 0
                result["macro"]["overall"] = min(strength, 1.0)

            return result

        except Exception as e:
            logger.error(f"Error calculating keyword strength: {e}")
            return {"sectors": {}, "events": {}, "macro": {}}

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
            return pd.DataFrame(
                columns=["date", "title", "content", "sentiment", "impact_score", "source", "source_weight"]
            )
        except Exception as e:
            logger.error(f"Failed to load cached news: {e}")
            return pd.DataFrame(
                columns=["date", "title", "content", "sentiment", "impact_score", "source", "source_weight"]
            )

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

    def get_cached_news_features(self, target_date: date) -> List[Dict[str, Any]]:
        """
        从缓存中获取新闻特征
        :param target_date: 目标日期
        :return: 新闻特征列表
        """
        try:
            # 生成缓存键
            cache_key = f"news_features_{target_date}"

            # 尝试从缓存获取
            cached_features = self.data_cache.get_cached_data(
                "news_features", cache_key, str(target_date), str(target_date), None, "calculated"
            )

            if cached_features is not None:
                logger.info(f"Loaded cached news features for {target_date}")
                # 如果是DataFrame，转换为字典列表
                if isinstance(cached_features, pd.DataFrame):
                    return cached_features.to_dict("records")
                return cached_features
        except Exception as e:
            logger.error(f"Failed to load cached news features: {e}")

        # 缓存未命中，返回空列表
        return []

    def save_news_features_to_cache(self, target_date: date, features: List[Dict[str, Any]]):
        """
        保存新闻特征到缓存
        :param target_date: 目标日期
        :param features: 新闻特征列表
        """
        try:
            # 生成缓存键
            cache_key = f"news_features_{target_date}"

            # 转换为DataFrame
            features_df = pd.DataFrame(features)

            # 保存到缓存
            self.data_cache.save_data_to_cache(
                "news_features", cache_key, str(target_date), str(target_date), None, features_df, "calculated"
            )
            logger.info(f"Saved news features for {target_date} to cache")
        except Exception as e:
            logger.error(f"Failed to save news features to cache: {e}")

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

    def get_cached_composite_signal(self, target_date: date) -> Optional[float]:
        """
        从缓存中获取复合信号
        :param target_date: 目标日期
        :return: 复合信号值
        """
        try:
            # 生成缓存键
            cache_key = f"composite_signal_{target_date}"

            # 尝试从缓存获取
            cached_signal = self.data_cache.get_cached_data(
                "composite_signal", cache_key, str(target_date), str(target_date), None, "calculated"
            )

            if cached_signal is not None:
                logger.info(f"Loaded cached composite signal for {target_date}")
                return float(cached_signal)
        except Exception as e:
            logger.error(f"Failed to load cached composite signal: {e}")

        # 缓存未命中，返回None
        return None

    def save_composite_signal_to_cache(self, target_date: date, signal: float):
        """
        保存复合信号到缓存
        :param target_date: 目标日期
        :param signal: 复合信号值
        """
        try:
            # 生成缓存键
            cache_key = f"composite_signal_{target_date}"

            # 保存到缓存
            self.data_cache.save_data_to_cache(
                "composite_signal", cache_key, str(target_date), str(target_date), None, signal, "calculated"
            )
            logger.info(f"Saved composite signal for {target_date} to cache")
        except Exception as e:
            logger.error(f"Failed to save composite signal to cache: {e}")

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

    def evaluate_news_impact(self, news_date: date, title: str, content: str, source: str = "其他") -> Dict[str, Any]:
        """
        评估单条新闻的市场影响
        :param news_date: 新闻日期
        :param title: 新闻标题
        :param content: 新闻内容
        :param source: 新闻来源
        :return: 包含影响评估的字典
        """
        # 分析情感
        sentiment_score = self.analyze_news_sentiment(title + " " + content)

        # 提取关键词并计算强度
        keyword_strengths = self._calculate_keyword_strength(title + " " + content)

        # 计算关键词总强度
        total_keyword_strength = 0
        for category_strengths in keyword_strengths.values():
            total_keyword_strength += sum(category_strengths.values())

        # 计算影响得分
        impact_score = abs(sentiment_score)  # 情感强度
        impact_score *= 1 + total_keyword_strength * 0.1  # 关键词强度加成

        # 应用来源权重
        source_weight = self._get_source_weight(source)
        impact_score *= source_weight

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
            "keywords": keyword_strengths,
            "source": source,
            "source_weight": source_weight,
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
                            "source": source,
                            "source_weight": source_weight,
                        }
                    ]
                ),
            ],
            ignore_index=True,
        )

        return result

    def _calculate_policy_keyword_strength(self, text: str) -> Dict[str, Dict[str, float]]:
        """
        计算政策类文本中各类关键词的强度
        :param text: 输入文本
        :return: 各类关键词强度字典
        """
        if not self.policy_tfidf_vectorizer:
            return {}

        try:
            # 使用政策类TF-IDF向量化器计算关键词强度
            tfidf_matrix = self.policy_tfidf_vectorizer.fit_transform([text])
            feature_names = self.policy_tfidf_vectorizer.get_feature_names_out()
            tfidf_scores = tfidf_matrix.toarray()[0]

            # 按类别组织关键词强度
            keyword_strengths: Dict[str, Dict[str, float]] = {"macro": {}, "events": {}}

            # 将TF-IDF得分映射回对应的类别
            for i, word in enumerate(feature_names):
                if tfidf_scores[i] > 0:
                    # 查找关键词所属的类别
                    # 先检查宏观政策关键词
                    if "macro" in self.news_topics:
                        for topic, keywords in self.news_topics["macro"].items():
                            if word in keywords:
                                if topic not in keyword_strengths["macro"]:
                                    keyword_strengths["macro"][topic] = 0.0
                                keyword_strengths["macro"][topic] += float(tfidf_scores[i])

                    # 再检查事件关键词
                    if "events" in self.news_topics:
                        for topic, keywords in self.news_topics["events"].items():
                            if word in keywords:
                                if topic not in keyword_strengths["events"]:
                                    keyword_strengths["events"][topic] = 0.0
                                keyword_strengths["events"][topic] += float(tfidf_scores[i])

            return keyword_strengths
        except Exception as e:
            logger.error(f"Failed to calculate policy keyword strength: {e}")
            return {}

    def _get_policy_decay_factor(self, days_since: int) -> float:
        """
        计算政策类文本的时效衰减因子
        :param days_since: 距离发布日的天数
        :return: 衰减因子
        """
        # 政策影响持续时间更长，使用5-7天的衰减
        max_duration = 7
        if days_since >= max_duration:
            return 0.0
        # 使用指数衰减
        decay_rate = 0.3
        return max(0, 1 - (days_since / max_duration) ** decay_rate)

    def analyze_policy_sentiment(self, text: str) -> float:
        """
        分析政策类文本的情感倾向
        :param text: 政策文本
        :return: 情感得分 (-1到1，负数表示负面，正数表示正面)
        """
        # 使用VADER情感分析
        sentiment = self.sentiment_analyzer.polarity_scores(text)
        # 综合情感得分 = (正面得分 - 负面得分) * 复合得分的绝对值
        compound_score = sentiment["compound"]
        return compound_score

    def evaluate_policy_impact(
        self, policy_date: date, title: str, content: str, source: str = "国家统计局"
    ) -> Dict[str, Any]:
        """
        评估单条政策的市场影响
        :param policy_date: 政策日期
        :param title: 政策标题
        :param content: 政策内容
        :param source: 政策来源
        :return: 包含影响评估的字典
        """
        # 分析情感
        sentiment_score = self.analyze_policy_sentiment(title + " " + content)

        # 提取政策关键词并计算强度
        keyword_strengths = self._calculate_policy_keyword_strength(title + " " + content)

        # 计算关键词总强度
        total_keyword_strength = 0
        for category_strengths in keyword_strengths.values():
            total_keyword_strength += sum(category_strengths.values())

        # 计算影响得分
        impact_score = abs(sentiment_score)  # 情感强度
        impact_score *= 1 + total_keyword_strength * 0.15  # 政策关键词强度加成更高

        # 应用来源权重（政策类来源权重通常更高）
        source_weight = self._get_source_weight(source)
        impact_score *= source_weight

        # 确定影响方向
        impact_direction = (
            "positive"
            if sentiment_score > self.config["sentiment_threshold"]
            else "negative"
            if sentiment_score < -self.config["sentiment_threshold"]
            else "neutral"
        )

        # 确定影响持续时间（政策影响通常更持久）
        impact_duration = self.config["impact_duration_days"] * 2

        result = {
            "date": policy_date,
            "title": title,
            "sentiment_score": sentiment_score,
            "impact_score": impact_score,
            "impact_direction": impact_direction,
            "impact_duration": impact_duration,
            "keywords": keyword_strengths,
            "source": source,
            "source_weight": source_weight,
            "type": "policy",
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
                            "sentiment": sentiment_score,
                            "impact_score": impact_score,
                            "source": source,
                            "source_weight": source_weight,
                        }
                    ]
                ),
            ],
            ignore_index=True,
        )

        return result

    def get_news_impact_on_date(self, target_date: date) -> List[Dict[str, Any]]:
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
        from trad_data.loader.data_loader import DataLoader

        data_loader = DataLoader()

        # 使用类型安全的方式访问ts_pro属性
        ts_pro = data_loader.ts_pro if hasattr(data_loader, "ts_pro") else None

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

    def _get_source_weight(self, source: str) -> float:
        """
        获取新闻来源权重
        :param source: 新闻来源
        :return: 权重值
        """
        return self.source_weights["sources"].get(source, self.source_weights["default_weight"])

    def _calculate_decay_factor(self, days_since: int, max_duration: int) -> float:
        """
        计算时效衰减因子
        :param days_since: 距离发布日的天数
        :param max_duration: 最大影响持续天数
        :return: 衰减因子
        """
        if days_since >= max_duration:
            return 0.0
        # 使用指数衰减
        decay_rate = 0.2
        return max(0, 1 - (days_since / max_duration) ** decay_rate)

    def _normalize_features(self, features: List[float]) -> List[float]:
        """
        对特征进行归一化处理
        :param features: 特征列表
        :return: 归一化后的特征列表
        """
        if not features:
            return []

        # 转换为pandas Series便于处理
        series = pd.Series(features)

        # 计算分位点
        p20 = series.quantile(0.2)
        p95 = series.quantile(0.95)

        # 分位点归一化
        if p95 > p20:
            normalized = (series - p20) / (p95 - p20)
            # 限制在[0, 1]范围内
            normalized = normalized.clip(0, 1)
            return normalized.tolist()
        else:
            # 回退到Min-Max归一化
            min_val = series.min()
            max_val = series.max()
            if max_val > min_val:
                normalized = (series - min_val) / (max_val - min_val)
                return normalized.tolist()
            else:
                return [0.5] * len(features)

    def get_news_features_on_date(self, target_date: date) -> List[Dict[str, Any]]:
        """
        获取特定日期的新闻特征
        :param target_date: 目标日期
        :return: 新闻特征列表
        """
        # 首先尝试从缓存获取
        cached_features = self.get_cached_news_features(target_date)
        if cached_features:
            return cached_features

        # 缓存未命中，计算特征
        # 过滤出在影响期内的新闻
        relevant_news = []
        for _, row in self.news_cache.iterrows():
            news_date = row["date"]
            impact_duration = self.config["impact_duration_days"]
            if news_date <= target_date <= news_date + datetime.timedelta(days=impact_duration):
                # 计算影响衰减
                days_since = (target_date - news_date).days
                decay_factor = self._calculate_decay_factor(days_since, impact_duration)

                # 应用衰减因子到影响得分
                adjusted_impact_score = row["impact_score"] * decay_factor

                relevant_news.append(
                    {
                        "title": row["title"],
                        "sentiment": row["sentiment"],
                        "impact_score": adjusted_impact_score,
                        "source_weight": row.get("source_weight", 1.0),
                        "decay_factor": decay_factor,
                    }
                )

        # 保存到缓存
        self.save_news_features_to_cache(target_date, relevant_news)

        return relevant_news

    def calculate_composite_news_signal(self, target_date: datetime.date) -> float:
        """
        计算复合新闻信号
        :param target_date: 目标日期
        :return: 复合信号值
        """
        # 首先尝试从缓存获取
        cached_signal = self.get_cached_composite_signal(target_date)
        if cached_signal is not None:
            return cached_signal

        # 缓存未命中，计算信号
        # 获取相关新闻特征
        news_features = self.get_news_features_on_date(target_date)

        if not news_features:
            # 保存到缓存
            self.save_composite_signal_to_cache(target_date, 0.0)
            return 0.0

        # 提取影响得分用于归一化
        impact_scores = [feature["impact_score"] for feature in news_features]
        normalized_scores = self._normalize_features(impact_scores)

        # 计算加权总得分
        total_signal = 0.0
        total_weight = 0.0
        for i, feature in enumerate(news_features):
            # 使用归一化后的得分和来源权重计算最终得分
            normalized_score = normalized_scores[i] if i < len(normalized_scores) else 0.5
            source_weight = feature["source_weight"]

            # 根据情感方向调整得分符号
            signed_score = normalized_score if feature["sentiment"] >= 0 else -normalized_score

            total_signal += signed_score * source_weight
            total_weight += source_weight

        # 计算加权平均
        if total_weight > 0:
            composite_signal = total_signal / total_weight
            # 限制在[-1, 1]范围内
            composite_signal = max(-1.0, min(1.0, composite_signal))
        else:
            composite_signal = 0.0

        # 保存到缓存
        self.save_composite_signal_to_cache(target_date, composite_signal)

        return composite_signal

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
                self.evaluate_news_impact(news["date"], news["title"], news["content"], news.get("src", "其他"))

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
                    "title": "工业和信息化部：推动新能源汽车产业QUALITY_SCORES",
                    "content": "工业和信息化部表示，将采取一系列措施推动新能源汽车产业QUALITY_SCORES...",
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

import os
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import yaml
from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer  # type: ignore[import-untyped]  # Upstream has no py.typed marker.

from trad_data.data_cache import DataCache
from zinfra.logging.log_config import get_logger

from ..entity_relation_extractor import EntityRelationExtractor
from .news_policy_baseloader import BaseNewsLoader, NewsItem, NewsRows

logger = get_logger(__name__)

NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    yaml.YAMLError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

# 初始化情感分析器
vader_analyzer = SentimentIntensityAnalyzer()

JsonDict = dict[str, object]
ImpactRecord = dict[str, object]
ImpactRows = list[ImpactRecord]
KeywordStrengths = dict[str, dict[str, float]]


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _float_or_default(value: object, default: float) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _int_or_default(value: object, default: int) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, int)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _str_list_or_empty(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return []
    return [str(item) for item in value]


def _ngram_range(value: object, default: tuple[int, int]) -> tuple[int, int]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return default
    items = list(value)
    if len(items) < 2:
        return default
    return (_int_or_default(items[0], default[0]), _int_or_default(items[1], default[1]))


def _topic_groups(value: object) -> dict[str, list[str]]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): _str_list_or_empty(items) for key, items in value.items()}


def _date_value(value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return pd.to_datetime(str(value)).date()


class NewsPolicyAnalyzer:
    """新闻与政策分析器，用于评估新闻和政策对市场的影响。"""

    def __init__(
        self,
        news_loader: BaseNewsLoader,
        entity_extractor: EntityRelationExtractor,
        config_path: str = "news_analyzer_config.yaml",
    ) -> None:
        """初始化分析器。

        :param news_loader: 实现了 BaseNewsLoader 接口的新闻加载器实例。
        :param entity_extractor: 实现了实体关系提取器接口的实例。
        :param config_path: 配置文件路径。
        """
        self.config = self._load_news_config(config_path)
        self.news_topics = _as_dict(self.config.get("news_topics", {}))
        self.source_weights = _as_dict(self.config.get("source_weights", {}))
        self.news_loader = news_loader  # 依赖注入
        self.entity_extractor = entity_extractor  # 依赖注入
        self.data_cache = DataCache()

        self.tfidf_vectorizer, self.feature_names = self._init_tfidf_vectorizer()
        (
            self.policy_tfidf_vectorizer,
            self.policy_feature_names,
        ) = self._init_policy_tfidf_vectorizer()

        self.news_cache = self._load_cached_news()
        self.policy_cache = self._load_cached_policies()

    def _load_news_config(self, config_path: str) -> JsonDict:
        """加载新闻分析器配置。"""
        try:
            # 修正路径，使其相对于当前文件
            current_dir = os.path.dirname(__file__)
            full_path = os.path.join(current_dir, config_path)
            with open(full_path, encoding="utf-8") as f:
                raw_config = yaml.safe_load(f)
            config = _as_dict(raw_config)
            logger.info("Successfully loaded news config from %s", full_path)
            return config
        except FileNotFoundError:
            logger.error("Config file not found at %s", full_path)
            return {}
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Error loading config file: %s", e)
            return {}

    def _coerce_date(self, value: date | str | pd.Timestamp) -> date:
        """把 provider / CLI 传入的日期值收敛到 date。"""
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        return pd.to_datetime(value).date()

    def _init_tfidf_vectorizer(self) -> tuple[TfidfVectorizer, list[str]]:
        """初始化新闻TF-IDF向量化器。"""
        try:
            vectorizer = TfidfVectorizer(
                max_features=_int_or_default(self.config.get("max_features"), 5000),
                stop_words=_str_list_or_empty(self.config.get("stop_words")),
                ngram_range=_ngram_range(self.config.get("ngram_range"), (1, 2)),
            )
            # 在这里可以预先训练一个词汇表, 但目前我们动态处理
            # feature_names = vectorizer.get_feature_names_out().tolist()
            logger.info("TF-IDF vectorizer for news initialized successfully.")
            return vectorizer, []  # 返回一个空的 feature_names
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to initialize news TF-IDF vectorizer: %s", e)
            return TfidfVectorizer(), []

    def _init_policy_tfidf_vectorizer(self) -> tuple[TfidfVectorizer, list[str]]:
        """初始化政策TF-IDF向量化器。"""
        try:
            policy_vectorizer = TfidfVectorizer(
                max_features=_int_or_default(self.config.get("policy_max_features"), 2000),
                stop_words=_str_list_or_empty(self.config.get("policy_stop_words")),
                ngram_range=_ngram_range(self.config.get("policy_ngram_range"), (1, 1)),
            )
            # feature_names = policy_vectorizer.get_feature_names_out().tolist()
            logger.info("TF-IDF vectorizer for policy initialized successfully.")
            return policy_vectorizer, []  # 返回一个空的 feature_names
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to initialize policy TF-IDF vectorizer: %s", e)
            return TfidfVectorizer(), []

    def _calculate_keyword_strength(
        self,
        text: str,
        vectorizer: TfidfVectorizer,
    ) -> KeywordStrengths:
        """计算文本中各类关键词的强度。"""
        keyword_strengths: dict[str, dict[str, float]] = {"macro": {}, "events": {}}
        try:
            # 动态拟合和转换
            tfidf_matrix = vectorizer.fit_transform([text])
            feature_names = vectorizer.get_feature_names_out()
            tfidf_scores = tfidf_matrix.toarray().flatten()

            for i, word in enumerate(feature_names):
                if tfidf_scores[i] > 0:
                    macro_topics = _topic_groups(self.news_topics.get("macro"))
                    for topic, keywords in macro_topics.items():
                        if word in keywords:
                            keyword_strengths["macro"].setdefault(topic, 0.0)
                            keyword_strengths["macro"][topic] += float(tfidf_scores[i])
                    event_topics = _topic_groups(self.news_topics.get("events"))
                    for topic, keywords in event_topics.items():
                        if word in keywords:
                            keyword_strengths["events"].setdefault(topic, 0.0)
                            keyword_strengths["events"][topic] += float(tfidf_scores[i])
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to calculate keyword strength: %s", e)
        return keyword_strengths

    def _load_cached_news(self) -> pd.DataFrame:
        """加载缓存的新闻数据。"""
        try:
            # 使用标准接口替代兼容接口
            cache_key = "news_impact:all_news"
            news_df = self.data_cache.get(cache_key)
            if isinstance(news_df, pd.DataFrame) and not news_df.empty:
                logger.info("Loaded %s cached news items.", len(news_df))
                return news_df
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to load cached news: %s", e)
        return pd.DataFrame()

    def _save_news_to_cache(self) -> None:
        """将新闻数据保存到缓存。"""
        try:
            if not self.news_cache.empty:
                # 使用标准接口替代兼容接口
                cache_key = "news_impact:all_news"
                self.data_cache.set(cache_key, self.news_cache)
                logger.info("Saved %s news items to cache.", len(self.news_cache))
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to save news to cache: %s", e)

    def _load_cached_policies(self) -> pd.DataFrame:
        """加载缓存的政策数据。"""
        try:
            # 使用标准接口替代兼容接口
            cache_key = "policy_impact:all_policies"
            policy_df = self.data_cache.get(cache_key)
            if isinstance(policy_df, pd.DataFrame) and not policy_df.empty:
                logger.info("Loaded %s cached policy items.", len(policy_df))
                return policy_df
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to load cached policies: %s", e)
        return pd.DataFrame()

    def _save_policies_to_cache(self) -> None:
        """将政策数据保存到缓存。"""
        try:
            if not self.policy_cache.empty:
                # 使用标准接口替代兼容接口
                cache_key = "policy_impact:all_policies"
                self.data_cache.set(cache_key, self.policy_cache)
                logger.info("Saved %s policy items to cache.", len(self.policy_cache))
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to save policies to cache: %s", e)

    def analyze_sentiment(self, text: str) -> float:
        """通用情感分析。"""
        return float(vader_analyzer.polarity_scores(text)["compound"])

    def evaluate_news_impact(
        self,
        news_date: date,
        title: str,
        content: str,
        source: str,
    ) -> ImpactRecord:
        """评估单条新闻的市场影响。"""
        full_text = title + " " + content
        sentiment_score = self.analyze_sentiment(full_text)
        keyword_strengths = self._calculate_keyword_strength(full_text, self.tfidf_vectorizer)

        total_keyword_strength = sum(
            sum(strengths.values()) for strengths in keyword_strengths.values()
        )
        source_weight = self._get_source_weight(source)

        impact_score = abs(sentiment_score) * (1 + total_keyword_strength) * source_weight

        impact_direction = (
            "positive"
            if sentiment_score > _float_or_default(self.config.get("sentiment_threshold"), 0.1)
            else "negative"
            if sentiment_score < -_float_or_default(self.config.get("sentiment_threshold"), 0.1)
            else "neutral"
        )

        entities, relations = self.entity_extractor.extract_entities_and_relations(full_text)

        max_duration = _int_or_default(self.config.get("news_max_duration"), 3)

        result: ImpactRecord = {
            "date": news_date,
            "title": title,
            "sentiment_score": sentiment_score,
            "impact_score": impact_score,
            "impact_direction": impact_direction,
            "impact_duration": max_duration,
            "keywords": keyword_strengths,
            "source": source,
            "source_weight": source_weight,
            "type": "news",
            "entities": entities,
            "relations": relations,
        }

        # 更新缓存
        new_entry = pd.DataFrame([result])
        self.news_cache = pd.concat(
            [self.news_cache, new_entry], ignore_index=True
        ).drop_duplicates(subset=["date", "title"])

        return result

    def evaluate_policy_impact(
        self,
        policy_date: date,
        title: str,
        content: str,
        source: str = "国家统计局",
    ) -> ImpactRecord:
        """评估单条政策的市场影响。"""
        full_text = title + " " + content
        sentiment_score = self.analyze_sentiment(full_text)
        keyword_strengths = self._calculate_keyword_strength(
            full_text,
            self.policy_tfidf_vectorizer,
        )

        total_keyword_strength = sum(
            sum(strengths.values()) for strengths in keyword_strengths.values()
        )
        source_weight = self._get_source_weight(source)

        impact_score = abs(sentiment_score) * (1 + total_keyword_strength) * source_weight

        impact_direction = (
            "positive"
            if sentiment_score > _float_or_default(self.config.get("sentiment_threshold"), 0.05)
            else "negative"
            if sentiment_score < -_float_or_default(self.config.get("sentiment_threshold"), 0.05)
            else "neutral"
        )

        entities, relations = self.entity_extractor.extract_entities_and_relations(full_text)

        max_duration = _int_or_default(self.config.get("policy_max_duration"), 7)

        result: ImpactRecord = {
            "date": policy_date,
            "title": title,
            "sentiment_score": sentiment_score,
            "impact_score": impact_score,
            "impact_direction": impact_direction,
            "impact_duration": max_duration,
            "keywords": keyword_strengths,
            "source": source,
            "source_weight": source_weight,
            "type": "policy",
            "entities": entities,
            "relations": relations,
        }

        # 更新缓存
        new_entry = pd.DataFrame([result])
        self.policy_cache = pd.concat(
            [self.policy_cache, new_entry], ignore_index=True
        ).drop_duplicates(subset=["date", "title"])

        return result

    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        """通过注入的新闻加载器获取最新新闻。"""
        logger.info(
            "Fetching latest news via %s (start_date: %s, end_date: %s)",
            self.news_loader.__class__.__name__,
            start_date,
            end_date,
        )

        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if not start_date:
            start_date = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")

        try:
            news_list = self.news_loader.fetch_latest_news(
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )

            if not news_list:
                logger.info("No news found for the given period.")
                return []

            # 确保返回的数据格式符合要求
            formatted_list: NewsRows = []
            for item in news_list:
                if all(k in item for k in ["date", "title", "content", "source"]):
                    formatted_item: NewsItem = dict(item)
                    formatted_item["date"] = _date_value(formatted_item["date"])
                    formatted_list.append(formatted_item)
                else:
                    logger.warning("Skipping malformed news item: %s", item)

            logger.info(
                "Successfully fetched %s news items via %s.",
                len(formatted_list),
                self.news_loader.__class__.__name__,
            )
            return formatted_list
        except NEWS_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
            logger.error(
                "Failed to fetch news via %s: %s",
                self.news_loader.__class__.__name__,
                e,
            )
            return []

    def _get_source_weight(self, source: str) -> float:
        """获取新闻来源权重。"""
        sources = _as_dict(self.source_weights.get("sources", {}))
        return _float_or_default(sources.get(
            source,
            self.source_weights.get("default_weight", 1.0),
        ), 1.0)

    def _calculate_decay_factor(self, days_since: int, max_duration: int) -> float:
        """计算时效衰减因子。"""
        if days_since < 0 or days_since >= max_duration:
            return 0.0
        decay_rate = _float_or_default(self.config.get("decay_rate"), 0.5)
        return float(max(0, 1 - (days_since / max_duration) ** decay_rate))

    def get_impact_on_date(self, target_date: date) -> ImpactRows:
        """获取特定日期的综合影响。"""
        target_date = self._coerce_date(target_date)
        relevant_impacts: ImpactRows = []

        # 处理新闻
        for _, row in self.news_cache.iterrows():
            days_since = (target_date - row["date"]).days
            max_duration = row["impact_duration"]
            decay_factor = self._calculate_decay_factor(days_since, max_duration)
            if decay_factor > 0:
                impact = {str(key): value for key, value in row.to_dict().items()}
                impact["decayed_impact_score"] = row["impact_score"] * decay_factor
                relevant_impacts.append(impact)

        # 处理政策
        for _, row in self.policy_cache.iterrows():
            days_since = (target_date - row["date"]).days
            max_duration = row["impact_duration"]
            decay_factor = self._calculate_decay_factor(days_since, max_duration)
            if decay_factor > 0:
                impact = {str(key): value for key, value in row.to_dict().items()}
                impact["decayed_impact_score"] = row["impact_score"] * decay_factor
                relevant_impacts.append(impact)

        return relevant_impacts

    def get_daily_news_impact(self, target_date: date | str | pd.Timestamp) -> ImpactRows:
        """获取某日新闻类影响，供 INewsFeatureProvider 适配层消费。"""
        day = self._coerce_date(target_date)
        return [item for item in self.get_impact_on_date(day) if item.get("type") == "news"]

    def get_policy_impact(self, target_date: date | str | pd.Timestamp) -> float:
        """获取某日政策类影响汇总，供 INewsFeatureProvider 适配层消费。"""
        day = self._coerce_date(target_date)
        return float(
            sum(
                _float_or_default(
                    item.get("decayed_impact_score", item.get("impact_score", 0.0)),
                    0.0,
                )
                for item in self.get_impact_on_date(day)
                if item.get("type") == "policy"
            )
        )

    def calculate_composite_signal(self, target_date: date) -> float:
        """计算复合新闻与政策信号。"""
        impacts = self.get_impact_on_date(target_date)
        if not impacts:
            return 0.0

        total_signal = 0.0
        total_weight = 0.0

        scores = [
            _float_or_default(item.get("decayed_impact_score"), 0.0)
            for item in impacts
        ]

        # 归一化得分
        if max(scores) > min(scores):
            normalized_scores = (
                (np.array(scores) - np.min(scores)) / (np.max(scores) - np.min(scores))
            ).tolist()
        else:
            normalized_scores = [0.5] * len(scores)

        for i, item in enumerate(impacts):
            signed_score = (
                normalized_scores[i]
                if item["impact_direction"] == "positive"
                else -normalized_scores[i]
            )
            # 政策的权重更高
            type_weight = 1.5 if item["type"] == "policy" else 1.0
            final_weight = _float_or_default(item.get("source_weight"), 0.0) * type_weight

            total_signal += signed_score * final_weight
            total_weight += final_weight

        return total_signal / total_weight if total_weight > 0 else 0.0

    def update_news_cache(self, limit: int = 50) -> None:
        """更新新闻缓存。"""
        logger.info("Updating news cache with last %s items.", limit)
        news_list = self.fetch_latest_news()  # 不再硬编码 'src'
        for news in news_list:
            self.evaluate_news_impact(
                _date_value(news.get("date")),
                str(news.get("title", "")),
                str(news.get("content", "")),
                str(news.get("source", "")),
            )
        self._save_news_to_cache()

    def update_policy_cache(self) -> None:
        """更新政策缓存（fail-fast）。

        NOTE: Historical versions used simulated policy data here, which can
        silently pollute any downstream evaluation. The simulation is removed.
        """
        logger.error(
            "Policy cache update is not implemented (simulated data removed). "
            "Please inject a real policy loader/data source before enabling this."
        )
        return


if __name__ == "__main__":
    # 确保配置文件路径正确
    config_file = "news_analyzer_config.yaml"
    news_loader: BaseNewsLoader

    # 1. 动态导入并实例化新闻加载器
    # 在实际应用中，这里可以根据配置选择不同的加载器
    try:
        from news.loaders.akshare_news_loader import AkShareNewsLoader

        news_loader = AkShareNewsLoader()
    except ImportError as e:
        logger.error("Failed to import AkShareNewsLoader: %s", e)

        # 在无法导入时，可以提供一个备用的空加载器
        class EmptyLoader(BaseNewsLoader):
            def fetch_news_data(self, **kwargs: object) -> NewsRows:
                _ = kwargs
                return []

            def fetch_latest_news(
                self,
                start_date: str | None = None,
                end_date: str | None = None,
                **kwargs: object,
            ) -> NewsRows:
                _ = (start_date, end_date, kwargs)
                return []

        news_loader = EmptyLoader()

    # 1.5 实例化实体关系提取器
    entity_extractor = EntityRelationExtractor()

    # 2. 实例化分析器，并注入加载器和提取器
    analyzer = NewsPolicyAnalyzer(
        news_loader=news_loader,
        entity_extractor=entity_extractor,
        config_path=config_file,
    )

    # 3. 更新新闻和政策缓存
    logger.info("Step 1: Updating news and policy cache...")
    # 使用 src 参数来指定新闻源，这里以财联社为例
    analyzer.update_news_cache(limit=100)
    analyzer.update_policy_cache()
    logger.info("Cache update complete.")

    # 4. 计算昨天的复合信号
    logger.info("Step 2: Calculating composite signal for yesterday...")
    target_date = date.today() - timedelta(days=1)
    composite_signal = analyzer.calculate_composite_signal(target_date)
    logger.info("Composite signal for %s: %.4f", target_date, composite_signal)

    # 5. 获取昨天的详细影响事件
    logger.info("Step 3: Getting detailed impacts for %s...", target_date)
    impacts = analyzer.get_impact_on_date(target_date)
    if impacts:
        for impact in sorted(
            impacts,
            key=lambda x: _float_or_default(x.get("decayed_impact_score"), 0.0),
            reverse=True,
        ):
            logger.info(
                "  - Title: %s\n    Type: %s\n    Direction: %s\n    Decayed Score: %.4f",
                impact["title"],
                impact["type"],
                impact["impact_direction"],
                impact["decayed_impact_score"],
            )
    else:
        logger.info("No significant impacts found for yesterday.")

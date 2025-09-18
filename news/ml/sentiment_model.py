"""
新闻政策机器学习模型集成
包含BERT情感分析、LSTM政策影响预测、异常检测
"""

import json
import logging
from datetime import datetime
from typing import Any

import numpy as np

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# 模拟transformers库，用于离线测试
class MockBertModel:
    """BERT模型模拟器，用于离线测试"""

    def __init__(self):
        self.model_name = "mock-bert-chinese"

    def predict(self, texts: list[str]) -> list[dict[str, Any]]:
        """模拟情感预测"""
        results = []
        for text in texts:
            score = 0.0
            confidence = 0.5 + len(text) % 5 / 10.0  # 模拟置信度

            # 基于关键词的简单情感分析
            positive_words = ["支持", "增长", "利好", "鼓励"]
            negative_words = ["打击", "限制", "风险", "收紧"]

            for word in positive_words:
                if word in text:
                    score += 0.2
            for word in negative_words:
                if word in text:
                    score -= 0.2

            results.append(
                {
                    "sentiment_score": np.clip(score, -1.0, 1.0),
                    "confidence": confidence,
                    "probabilities": [1 - confidence, confidence]
                    if score > 0
                    else [confidence, 1 - confidence],
                }
            )
        return results


class MockTokenizer:
    """分词器模拟器"""

    def __init__(self):
        self.max_length = 512

    def encode(self, text: str, **kwargs):
        """模拟编码"""
        return [hash(c) % 1000 for c in text[: self.max_length]]


class NewsSentimentAnalyzer:
    """新闻情感分析器"""

    def __init__(self, device: str = "cpu"):
        self.device = device
        self.model = MockBertModel()
        self.tokenizer = MockTokenizer()

    def predict_sentiment(self, texts: list[str]) -> list[dict[str, Any]]:
        """预测文本情感"""
        if not texts:
            return []

        try:
            results = self.model.predict(texts)
            return [
                {
                    "sentiment_score": res["sentiment_score"],
                    "confidence": res["confidence"],
                    "probabilities": res["probabilities"],
                    "model": "mock-bert",
                }
                for res in results
            ]
        except Exception as e:
            logger.error(f"情感分析错误: {e}")
            return self._get_fallback_results(texts)

    def _get_fallback_results(self, texts: list[str]) -> list[dict[str, Any]]:
        """获取回退结果"""
        return [
            {
                "sentiment_score": 0.0,
                "confidence": 0.5,
                "probabilities": [0.5, 0.5],
                "model": "fallback",
            }
            for _ in texts
        ]

    def analyze_news_batch(self, news_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """批量分析新闻"""
        if not news_items:
            return []

        texts = [item.get("title", "") + " " + item.get("content", "") for item in news_items]
        sentiments = self.predict_sentiment(texts)

        results = []
        for i, item in enumerate(news_items):
            sentiment = sentiments[i]
            result = item.copy()
            result.update(
                {
                    "bert_sentiment": sentiment["sentiment_score"],
                    "sentiment_confidence": sentiment["confidence"],
                    "sentiment_model": sentiment["model"],
                }
            )
            results.append(result)

        return results


class PolicyFeatureEngineer:
    """政策特征工程"""

    def __init__(self):
        self.features = [
            "sentiment_score",
            "keyword_strength",
            "source_authority",
            "policy_category",
            "sector_relevance",
            "market_context",
            "volatility_index",
            "liquidity_impact",
            "time_decay_factor",
            "historical_response",
        ]

    def transform(self, data: dict[str, Any]) -> list[float]:
        """转换数据为特征向量"""
        return [float(data.get(f, 0.0)) for f in self.features]


class PolicyImpactPredictor:
    """政策影响预测器"""

    def __init__(self):
        self.model_path = "models/policy_impact_model"
        self.feature_engineer = PolicyFeatureEngineer()
        logger.info("政策影响预测器初始化完成")

    def predict_impact(self, policy_sequence: list[dict[str, Any]]) -> dict[str, Any]:
        """预测政策影响"""
        if not policy_sequence:
            return self._get_fallback_prediction()

        try:
            features = self._extract_features(policy_sequence)
            impact = self._lstm_predict(features)
            return {
                "predicted_impact": impact,
                "confidence": 0.75,
                "direction": "positive" if impact > 0.5 else "negative",
                "model_used": "mock-lstm",
                "features": features,
            }
        except Exception as e:
            logger.error(f"政策影响预测错误: {e}")
            return self._get_fallback_prediction()

    def _extract_features(self, sequence: list[dict[str, float]]) -> list[float]:
        """提取特征序列"""
        if not sequence:
            return [0.0] * 10

        # 取最新7天的数据
        latest_sequence = sequence[-7:]
        features = []
        for day_data in latest_sequence:
            features.extend(self.feature_engineer.transform(day_data))

        # 填充或截断到固定长度 (假设模型需要 7 * num_features)
        target_length = 7 * len(self.feature_engineer.features)
        if len(features) < target_length:
            features.extend([0.0] * (target_length - len(features)))
        else:
            features = features[:target_length]

        return features

    def _lstm_predict(self, features: list[float]) -> float:
        """模拟LSTM预测"""
        # 简单的加权平均模拟
        weights = np.linspace(0.5, 1.5, len(features))
        return float(np.clip(np.sum(np.array(features) * weights) / (len(features) or 1), 0, 1))

    def _get_fallback_prediction(self) -> dict[str, Any]:
        """获取回退预测"""
        return {
            "predicted_impact": 0.5,
            "confidence": 0.5,
            "direction": "neutral",
            "model_used": "fallback",
            "features": [],
        }


class NewsAnomalyDetector:
    """新闻异常检测器"""

    def __init__(self, contamination: float = 0.1):
        self.contamination = contamination
        self.is_fitted = False
        self.thresholds = {
            "extreme_sentiment": 0.9,
            "high_frequency": 3.0,  # 某类新闻在短时间内的标准差倍数
            "volume_spike": 2.0,  # 新闻量激增的标准差倍数
            "market_correlation": 0.8,  # 新闻情绪与市场波动的相关性
        }
        logger.info("新闻异常检测器初始化完成")

    def detect_anomalies(self, news_stream: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """检测新闻流中的异常"""
        anomalies = []
        if not news_stream:
            return anomalies

        for i, item in enumerate(news_stream):
            is_anomaly = False
            reasons = []

            # 规则1：极端情绪
            if abs(item.get("bert_sentiment", 0.0)) > self.thresholds["extreme_sentiment"]:
                is_anomaly = True
                reasons.append("extreme_sentiment")

            # 规则2：高频发布 (模拟)
            if i > 5:
                recent_times = [n.get("publish_time") for n in news_stream[i - 5 : i]]
                if len(recent_times) > 4:
                    is_anomaly = True
                    reasons.append("high_frequency")

            if is_anomaly:
                item["is_anomaly"] = True
                item["anomaly_reasons"] = reasons
                anomalies.append(item)

        return anomalies


# 主测试函数
def run_ml_pipeline_test():
    """运行机器学习流程测试"""
    # 1. 新闻情感分析测试
    sentiment_analyzer = NewsSentimentAnalyzer()
    news_data = [
        {"id": 1, "title": "央行宣布降准，利好实体经济", "content": "..."},
        {"id": 2, "title": "监管部门加强对平台经济的审查", "content": "..."},
        {"id": 3, "title": "新能源汽车销量持续增长", "content": "..."},
    ]
    analyzed_news = sentiment_analyzer.analyze_news_batch(news_data)

    print("=== 情感分析结果 ===")
    for item in analyzed_news:
        print(
            f"ID: {item['id']}, Sentiment: {item['bert_sentiment']:.2f}, "
            f"Conf: {item['sentiment_confidence']:.2f}"
        )

    # 2. 政策影响预测测试
    impact_predictor = PolicyImpactPredictor()
    policy_seq = [
        {"sentiment_score": 0.7, "keyword_strength": 0.8, "source_authority": 0.9},
        {"sentiment_score": 0.6, "keyword_strength": 0.7, "source_authority": 0.9},
    ]
    policy_prediction = impact_predictor.predict_impact(policy_seq)

    print("\n=== 政策影响预测结果 ===")
    print(f"Predicted Impact: {policy_prediction['predicted_impact']:.3f}")
    print(f"Direction: {policy_prediction['direction']}")

    # 3. 异常检测测试
    anomaly_detector = NewsAnomalyDetector()
    analyzed_news.append(
        {
            "id": 4,
            "title": "突发！某公司股价暴跌90%！",
            "content": "...",
            "bert_sentiment": -0.95,
            "sentiment_confidence": 0.99,
            "publish_time": datetime.now(),
        }
    )
    anomalies = anomaly_detector.detect_anomalies(analyzed_news)

    print("\n=== 异常新闻检测结果 ===")
    for anomaly in anomalies:
        print(f"ID: {anomaly['id']}, Reasons: {anomaly['anomaly_reasons']}")

    # 整合结果
    results = {
        "sentiment_analysis": analyzed_news,
        "policy_prediction": policy_prediction,
        "anomalies": anomalies,
    }

    return results


if __name__ == "__main__":
    test_results = run_ml_pipeline_test()

    # 保存测试结果
    with open("news_ml_test_results.json", "w", encoding="utf-8") as f:
        # 自定义JSON序列化
        def default_serializer(o):
            if isinstance(o, datetime | np.ndarray):
                return str(o)
            raise TypeError(f"Object of type {o.__class__.__name__} is not JSON serializable")

        json.dump(test_results, f, ensure_ascii=False, indent=2, default=default_serializer)

    print("\n测试结果已保存到 news_ml_test_results.json")

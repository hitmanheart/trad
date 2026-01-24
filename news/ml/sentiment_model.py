"""新闻情绪机器学习模型集合（实验/占位）

注意：该模块当前未接入可回放、可验证的真实模型与数据源；生产路径必须 fail-fast。
"""

import json
import logging
from datetime import datetime
from typing import Any

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# 模拟numpy功能，避免导入问题
class NumpySimulator:
    @staticmethod
    def linspace(start, stop, num):
        if num <= 1:
            return [start]
        step = (stop - start) / (num - 1) if num > 1 else 0
        return [start + i * step for i in range(num)]

    @staticmethod
    def array(data):
        return data

    @staticmethod
    def sum(data):
        return sum(data)

    @staticmethod
    def clip(value, min_val, max_val):
        return max(min_val, min(max_val, value))


# 模拟 transformers 库，用于离线测试
class MockBertModel:
    """BERT模型模拟器，用于离线测试"""

    def __init__(self):
        self.model_name = "mock-bert-chinese"

    def predict(self, texts: list[str]) -> list[dict[str, Any]]:
        """模拟预测"""
        results = []
        for text in texts:
            score = 0.0
            confidence = 0.5 + len(text) % 5 / 10.0  # 模拟置信度
            # 用于简单的情感词汇检测
            positive_words = ["上涨", "利好", "利好", "增长"]
            negative_words = ["下跌", "暴跌", "风险", "紧张"]

            for word in positive_words:
                if word in text:
                    score += 0.2
            for word in negative_words:
                if word in text:
                    score -= 0.2

            # 限制在[-1,1]范围内
            score = max(-1.0, min(1.0, score))

            results.append(
                {
                    "sentiment_score": score,
                    "confidence": confidence,
                    "probabilities": [1 - confidence, confidence]
                    if score > 0
                    else [confidence, 1 - confidence],
                },
            )
        return results


class MockTokenizer:
    """模拟分词器"""

    def __init__(self):
        self.max_length = 512

    def encode(self, text: str, **kwargs):
        """编码"""
        return [hash(c) % 1000 for c in text[: self.max_length]]


class NewsSentimentAnalyzer:
    """新闻情感分析器"""

    def __init__(self, device: str = "cpu"):
        # Fail-fast: this module previously returned mock/simulated predictions.
        # For production integrity, callers must integrate a real model backend
        # and SSOT data source before enabling this capability.
        raise RuntimeError(
            "news.ml.sentiment_model is experimental; real sentiment model is not integrated "
            "(mock predictions removed)."
        )

    def predict_sentiment(self, texts: list[str]) -> list[dict[str, Any]]:
        """情感预测"""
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
            logger.error(f"情感分析器异常: {e}")
            return self._get_fallback_results(texts)

    def _get_fallback_results(self, texts: list[str]) -> list[dict[str, Any]]:
        """回退结果"""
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
                },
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
        """转换为特征向量"""
        return [float(data.get(f, 0.0)) for f in self.features]


class PolicyImpactPredictor:
    """政策影响预测器"""

    def __init__(self):
        # Fail-fast: this file contained a mock LSTM predictor and fallback
        # confidences. Real capability must be backed by replayable inputs.
        raise RuntimeError(
            "news.ml.sentiment_model PolicyImpactPredictor is experimental; real model is not integrated "
            "(mock predictions removed)."
        )

    def predict_impact(self, policy_sequence: list[dict[str, Any]]) -> dict[str, Any]:
        """影响预测"""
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
            logger.error(f"政策影响预测器异常: {e}")
            return self._get_fallback_prediction()

    def _extract_features(self, sequence: list[dict[str, float]]) -> list[float]:
        """提取特征"""
        if not sequence:
            return [0.0] * 10

        # 限制长度?增加填充
        latest_sequence = sequence[-7:]
        features = []
        for day_data in latest_sequence:
            features.extend(self.feature_engineer.transform(day_data))

        # 填充到目标长度 (假设7 * num_features)
        target_length = 7 * len(self.feature_engineer.features)
        if len(features) < target_length:
            features.extend([0.0] * (target_length - len(features)))
        else:
            features = features[:target_length]

        return features

    def _lstm_predict(self, features: list[float]) -> float:
        """模拟LSTM预测"""
        # 使用模拟的numpy功能
        np = NumpySimulator()
        weights = np.linspace(0.5, 1.5, len(features))
        weighted_sum = np.sum([f * w for f, w in zip(features, weights, strict=False)])
        result = np.clip(weighted_sum / (len(features) or 1), 0, 1)
        return float(result)

    def _get_fallback_prediction(self) -> dict[str, Any]:
        """回退预测"""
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
            "high_frequency": 3.0,  # 消息频率阈值
            "volume_spike": 2.0,  # 消息量突增阈值
            "market_correlation": 0.8,  # 消息与市场走势的相关性阈值
        }
        logger.info("新闻异常检测器初始化完成")

    def detect_anomalies(self, news_stream: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """检测新闻流中的异常消息"""
        anomalies = []
        if not news_stream:
            return anomalies

        for i, item in enumerate(news_stream):
            is_anomaly = False
            reasons = []

            # 规则1ï¼情感极端?
            if abs(item.get("bert_sentiment", 0.0)) > self.thresholds["extreme_sentiment"]:
                is_anomaly = True
                reasons.append("extreme_sentiment")

            # 规则2ï¼高频消息(模拟)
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
    """端到端机器学习管道测试"""
    # 1. 新闻情感分析测试
    sentiment_analyzer = NewsSentimentAnalyzer()
    news_data = [
        {"id": 1, "title": "好消息ï¼好啊", "content": "..."},
        {"id": 2, "title": "坏消息ï¼强对冲", "content": "..."},
        {"id": 3, "title": "中性消息ï¼你好", "content": "..."},
    ]
    analyzed_news = sentiment_analyzer.analyze_news_batch(news_data)

    print("=== 新闻情感分析结果 ===")
    for item in analyzed_news:
        print(
            f"ID: {item['id']}, Sentiment: {item['bert_sentiment']:.2f}, "
            f"Conf: {item['sentiment_confidence']:.2f}",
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

    # 3. 异常消息检测测试
    anomaly_detector = NewsAnomalyDetector()
    analyzed_news.append(
        {
            "id": 4,
            "title": "坏消息ï¼价格跌90%ï¼?",
            "content": "...",
            "bert_sentiment": -0.95,
            "sentiment_confidence": 0.99,
            "publish_time": datetime.now(),
        },
    )
    anomalies = anomaly_detector.detect_anomalies(analyzed_news)

    print("\n=== 异常消息检测结果 ===")
    for anomaly in anomalies:
        print(f"ID: {anomaly['id']}, Reasons: {anomaly['anomaly_reasons']}")

    # 返回结果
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
        # 自定义JSON序列化器
        def default_serializer(o):
            if isinstance(o, datetime):
                return str(o)
            # 处理可能的数组类型
            if hasattr(o, "tolist"):
                return o.tolist()
            raise TypeError(f"Object of type {o.__class__.__name__} is not JSON serializable")

        json.dump(test_results, f, ensure_ascii=False, indent=2, default=default_serializer)

    print("\n测试结果已保存 news_ml_test_results.json")

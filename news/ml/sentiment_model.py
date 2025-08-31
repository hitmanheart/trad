"""
新闻政策机器学习模型集成
包含BERT情感分析、LSTM政策影响预测、异常检测
"""

import json
import logging

from datetime import datetime
from typing import Any, Dict, List

import numpy as np

# 配置日志
logger = logging.getLogger(__name__)


# 模拟transformers库，用于离线测试
class MockBertModel:
    """BERT模型模拟器，用于离线测试"""

    def __init__(self):
        self.model_name = "mock-bert-chinese"

    def predict_sentiment(self, texts: List[str]) -> List[Dict[str, float]]:
        """模拟情感预测"""
        results = []
        for text in texts:
            # 基于关键词的简单情感分析
            positive_words = ["利好", "上涨", "增长", "降准", "降息", "刺激", "支持"]
            negative_words = ["下跌", "风险", "危机", "收紧", "调控", "限制", "禁止"]

            score = 0.0
            for word in positive_words:
                if word in text:
                    score += 0.2
            for word in negative_words:
                if word in text:
                    score -= 0.2

            score = max(-1.0, min(1.0, score))
            confidence = 0.7 + abs(score) * 0.2

            results.append(
                {
                    "sentiment_score": score,
                    "confidence": confidence,
                    "probabilities": [1 - confidence, confidence] if score > 0 else [confidence, 1 - confidence],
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
        logger.info("新闻情感分析器初始化完成")

    def predict_sentiment(self, texts: List[str]) -> List[Dict[str, Any]]:
        """预测文本情感"""
        if not texts:
            return []

        try:
            results = self.model.predict_sentiment(texts)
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

    def _get_fallback_results(self, texts: List[str]) -> List[Dict[str, Any]]:
        """获取回退结果"""
        return [
            {"sentiment_score": 0.0, "confidence": 0.5, "probabilities": [0.5, 0.5], "model": "fallback"} for _ in texts
        ]

    def analyze_news_batch(self, news_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """批量分析新闻"""
        if not news_items:
            return []

        texts = [item.get("content", item.get("title", "")) for item in news_items]
        sentiments = self.predict_sentiment(texts)

        results = []
        for item, sentiment in zip(news_items, sentiments):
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


class PolicyImpactPredictor:
    """政策影响预测器"""

    def __init__(self):
        self.model_path = "models/policy_impact_model"
        self.feature_engineer = PolicyFeatureEngineer()
        logger.info("政策影响预测器初始化完成")

    def predict_impact(self, policy_sequence: List[Dict[str, float]]) -> Dict[str, Any]:
        """预测政策影响"""
        if not policy_sequence:
            return self._get_fallback_prediction()

        try:
            # 提取特征
            features = self._extract_features(policy_sequence)

            # 模拟LSTM预测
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

    def _extract_features(self, sequence: List[Dict[str, float]]) -> List[float]:
        """提取特征序列"""
        if not sequence:
            return [0.0] * 10

        # 取最新7天的数据
        recent = sequence[-7:] if len(sequence) >= 7 else sequence

        features = []
        for day_data in recent:
            features.extend(
                [
                    day_data.get("sentiment_score", 0.0),
                    day_data.get("keyword_strength", 0.0),
                    day_data.get("source_authority", 0.0),
                    day_data.get("sector_relevance", 0.0),
                    day_data.get("market_context", 0.0),
                    day_data.get("volatility_index", 0.0),
                    day_data.get("liquidity_impact", 0.0),
                    day_data.get("time_decay_factor", 1.0),
                ]
            )

        # 填充或截断到固定长度
        target_length = 80  # 7天 * 10特征 + 10额外特征
        if len(features) < target_length:
            features.extend([0.0] * (target_length - len(features)))
        else:
            features = features[:target_length]

        return features

    def _lstm_predict(self, features: List[float]) -> float:
        """模拟LSTM预测"""
        # 简单的加权平均模拟
        weights = np.linspace(0.1, 1.0, len(features))
        weighted_sum = sum(f * w for f, w in zip(features, weights))
        total_weight = sum(weights)

        impact = weighted_sum / total_weight if total_weight > 0 else 0.5
        return max(0.0, min(1.0, impact))

    def _get_fallback_prediction(self) -> Dict[str, Any]:
        """获取回退预测"""
        return {
            "predicted_impact": 0.5,
            "confidence": 0.5,
            "direction": "neutral",
            "model_used": "fallback",
            "features": [],
        }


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

    def transform(self, data: Dict[str, Any]) -> List[float]:
        """转换数据为特征向量"""
        return [data.get(f, 0.0) for f in self.features]


class NewsAnomalyDetector:
    """新闻异常检测器"""

    def __init__(self, contamination: float = 0.1):
        self.contamination = contamination
        self.is_fitted = False
        self.thresholds = {
            "extreme_sentiment": 0.9,
            "high_frequency": 3.0,
            "volume_spike": 2.0,
            "market_correlation": 0.8,
        }
        logger.info("新闻异常检测器初始化完成")

    def detect_anomalies(self, news_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """检测异常"""
        if not news_data:
            return []

        try:
            anomalies = []

            for item in news_data:
                anomaly_score = self._calculate_anomaly_score(item)

                if anomaly_score > 0.7:  # 异常阈值
                    anomaly_type = self._classify_anomaly(item)

                    anomalies.append(
                        {
                            "news_item": item,
                            "anomaly_score": anomaly_score,
                            "anomaly_type": anomaly_type,
                            "detected_at": datetime.now().isoformat(),
                            "severity": self._get_severity(anomaly_score),
                        }
                    )

            return anomalies
        except Exception as e:
            logger.error(f"异常检测错误: {e}")
            return []

    def _calculate_anomaly_score(self, item: Dict[str, Any]) -> float:
        """计算异常分数"""
        score = 0.0

        # 情感异常
        sentiment = abs(item.get("sentiment_score", 0))
        if sentiment > self.thresholds["extreme_sentiment"]:
            score += 0.3

        # 频率异常
        frequency = item.get("news_frequency", 1)
        if frequency > self.thresholds["high_frequency"]:
            score += 0.2

        # 市场影响异常
        market_impact = abs(item.get("price_impact", 0))
        if market_impact > self.thresholds["volume_spike"]:
            score += 0.3

        # 相关性异常
        correlation = abs(item.get("market_correlation", 0))
        if correlation > self.thresholds["market_correlation"]:
            score += 0.2

        return min(1.0, score)

    def _classify_anomaly(self, item: Dict[str, Any]) -> str:
        """分类异常类型"""
        sentiment = abs(item.get("sentiment_score", 0))

        if sentiment > 0.9:
            return "extreme_sentiment"
        elif item.get("news_frequency", 1) > 3:
            return "high_frequency"
        elif abs(item.get("price_impact", 0)) > 2:
            return "market_impact"
        else:
            return "general_anomaly"

    def _get_severity(self, score: float) -> str:
        """获取严重等级"""
        if score >= 0.9:
            return "critical"
        elif score >= 0.8:
            return "high"
        elif score >= 0.7:
            return "medium"
        else:
            return "low"


class NewsMLManager:
    """新闻政策机器学习管理器"""

    def __init__(self):
        self.sentiment_analyzer = NewsSentimentAnalyzer()
        self.impact_predictor = PolicyImpactPredictor()
        self.anomaly_detector = NewsAnomalyDetector()
        logger.info("新闻政策ML管理器初始化完成")

    def process_news_pipeline(self, news_items: List[Dict[str, Any]]) -> Dict[str, Any]:
        """处理完整的新闻管道"""
        if not news_items:
            return {"analyzed_news": [], "anomalies": [], "policy_predictions": []}

        try:
            # 1. 情感分析
            analyzed_news = self.sentiment_analyzer.analyze_news_batch(news_items)

            # 2. 异常检测
            anomalies = self.anomaly_detector.detect_anomalies(analyzed_news)

            # 3. 政策影响预测（仅针对政策新闻）
            policy_news = [n for n in analyzed_news if n.get("type") == "policy"]
            policy_predictions = []

            if policy_news:
                # 按日期分组
                from collections import defaultdict

                daily_policies = defaultdict(list)

                for news in policy_news:
                    date = news.get("date", datetime.now().strftime("%Y-%m-%d"))
                    daily_policies[date].append(news)

                # 对每个日期进行预测
                for date, policies in daily_policies.items():
                    policy_sequence = [
                        {
                            "sentiment_score": p.get("bert_sentiment", 0),
                            "keyword_strength": p.get("keyword_strength", 0.5),
                            "source_authority": 0.9
                            if "央行" in p.get("title", "") or "国务院" in p.get("title", "")
                            else 0.7,
                            "sector_relevance": 0.8,
                            "market_context": 0.5,
                            "volatility_index": 0.3,
                            "liquidity_impact": 0.6,
                            "time_decay_factor": 1.0,
                            "historical_response": 0.7,
                        }
                        for p in policies
                    ]

                    prediction = self.impact_predictor.predict_impact(policy_sequence)
                    prediction["date"] = date
                    prediction["policy_count"] = len(policies)
                    policy_predictions.append(prediction)

            return {
                "analyzed_news": analyzed_news,
                "anomalies": anomalies,
                "policy_predictions": policy_predictions,
                "processing_time": datetime.now().isoformat(),
                "total_processed": len(news_items),
            }

        except Exception as e:
            logger.error(f"处理管道错误: {e}")
            return {
                "analyzed_news": news_items,
                "anomalies": [],
                "policy_predictions": [],
                "error": str(e),
                "processing_time": datetime.now().isoformat(),
            }

    def get_model_status(self) -> Dict[str, str]:
        """获取模型状态"""
        return {
            "sentiment_model": "mock-bert",
            "policy_model": "mock-lstm",
            "anomaly_model": "isolation-forest",
            "status": "operational",
        }


# 测试函数
def test_news_ml_system():
    """测试新闻政策ML系统"""

    # 创建测试数据
    test_news = [
        {
            "title": "央行宣布降准0.5个百分点",
            "content": "中国人民银行今日宣布下调金融机构存款准备金率0.5个百分点，释放长期资金约1万亿元。",
            "type": "policy",
            "date": "2024-01-15",
        },
        {
            "title": "科技股大幅上涨",
            "content": "今日科技板块整体上涨超过3%，主要受利好消息刺激，投资者情绪积极。",
            "type": "market",
            "date": "2024-01-15",
        },
        {
            "title": "房地产调控政策收紧",
            "content": "多地出台房地产调控政策，限制投资性购房，市场预期转弱。",
            "type": "policy",
            "date": "2024-01-14",
        },
    ]

    # 使用管理器处理
    manager = NewsMLManager()
    results = manager.process_news_pipeline(test_news)

    print("=== 新闻政策ML系统测试结果 ===")
    print(f"处理新闻数量: {results['total_processed']}")
    print(f"异常检测数量: {len(results['anomalies'])}")
    print(f"政策预测数量: {len(results['policy_predictions'])}")

    print("\n=== 情感分析结果 ===")
    for news in results["analyzed_news"]:
        print(f"标题: {news['title']}")
        print(f"情感分数: {news['bert_sentiment']:.3f}")
        print(f"置信度: {news['sentiment_confidence']:.3f}")
        print("-" * 50)

    print("\n=== 政策预测结果 ===")
    for pred in results["policy_predictions"]:
        print(f"日期: {pred['date']}")
        print(f"预测影响: {pred['predicted_impact']:.3f}")
        print(f"方向: {pred['direction']}")
        print(f"置信度: {pred['confidence']:.3f}")
        print("-" * 50)

    return results


if __name__ == "__main__":
    # 运行测试
    test_results = test_news_ml_system()

    # 保存测试结果
    with open("news_ml_test_results.json", "w", encoding="utf-8") as f:
        json.dump(test_results, f, ensure_ascii=False, indent=2)

    print("\n测试结果已保存到 news_ml_test_results.json")

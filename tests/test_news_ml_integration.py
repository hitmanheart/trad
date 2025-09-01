"""
新闻政策机器学习模型集成测试
测试BERT情感分析、LSTM政策预测、异常检测功能
"""

import os
import sys

import numpy as np
import pytest

# 添加项目根目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from news.ml.policy_impact_predictor import ModelTrainer
from news.ml.sentiment_model import NewsAnomalyDetector, NewsMLManager, NewsSentimentAnalyzer, PolicyImpactPredictor


class TestNewsSentimentAnalyzer:
    """测试BERT情感分析器"""

    def test_initialization(self):
        """测试初始化"""
        analyzer = NewsSentimentAnalyzer(device="cpu")
        assert analyzer.model is not None
        assert analyzer.tokenizer is not None

    def test_predict_sentiment(self):
        """测试情感预测"""
        analyzer = NewsSentimentAnalyzer(device="cpu")
        texts = ["央行宣布降准0.5个百分点", "科技股大幅上涨"]

        results = analyzer.predict_sentiment(texts)

        assert len(results) == 2
        for result in results:
            assert "sentiment_score" in result
            assert "confidence" in result
            assert "probabilities" in result
            assert -1 <= result["sentiment_score"] <= 1
            assert 0 <= result["confidence"] <= 1

    def test_analyze_news_batch(self):
        """测试批量新闻分析"""
        analyzer = NewsSentimentAnalyzer(device="cpu")
        news_items = [{"title": "央行降准", "content": "中国人民银行今日宣布...", "type": "policy"}]

        results = analyzer.analyze_news_batch(news_items)

        assert len(results) == 1
        assert "bert_sentiment" in results[0]
        assert "sentiment_confidence" in results[0]


class TestPolicyImpactPredictor:
    """测试政策影响预测器"""

    def test_initialization(self):
        """测试初始化"""
        predictor = PolicyImpactPredictor()
        assert predictor.model_path is not None
        assert predictor.feature_engineer is not None

    def test_fallback_prediction(self):
        """测试回退预测"""
        predictor = PolicyImpactPredictor()

        # 测试空序列
        result = predictor.predict_impact([])
        assert result["model_used"] == "fallback"
        assert "predicted_impact" in result
        assert "confidence" in result
        assert "direction" in result

    def test_prediction_with_data(self):
        """测试带数据的预测"""
        predictor = PolicyImpactPredictor()

        policy_sequence = [
            {
                "sentiment_score": 0.8,
                "keyword_strength": 0.9,
                "source_authority": 0.95,
                "policy_category": "货币政策",
                "sector_relevance": 0.85,
                "market_context": 0.2,
                "volatility_index": 0.3,
                "liquidity_impact": 0.4,
                "time_decay_factor": 1.0,
                "historical_response": 0.7,
            }
        ]

        result = predictor.predict_impact(policy_sequence)

        assert "predicted_impact" in result
        assert 0 <= result["predicted_impact"] <= 1
        assert "confidence" in result
        assert 0 <= result["confidence"] <= 1


class TestNewsAnomalyDetector:
    """测试异常检测器"""

    def test_initialization(self):
        """测试初始化"""
        detector = NewsAnomalyDetector()
        assert detector.contamination == 0.1

    def test_fallback_detection(self):
        """测试回退检测"""
        detector = NewsAnomalyDetector()

        # 测试空数据
        anomalies = detector.detect_anomalies([])
        assert anomalies == []

    def test_detection_with_data(self):
        """测试带数据的检测"""
        detector = NewsAnomalyDetector()

        # 创建测试数据
        test_data = [
            {
                "sentiment_score": 0.95,  # extreme_sentiment > 0.9
                "news_frequency": 4,  # high_frequency > 3.0
                "price_impact": 2.5,  # volume_spike > 2.0
                "market_correlation": 0.85,  # market_correlation > 0.8
            },
            {
                "sentiment_score": 0.1,
                "news_frequency": 1,
                "price_impact": 0.1,
                "market_correlation": 0.1,
            },
        ]

        # 检测异常
        anomalies = detector.detect_anomalies(test_data)

        assert isinstance(anomalies, list)
        assert len(anomalies) == 1  # Only the first item is an anomaly
        assert anomalies[0]["anomaly_score"] > 0.7

    def test_anomaly_classification(self):
        """测试异常分类"""
        detector = NewsAnomalyDetector()

        # 测试极端情感
        extreme_sentiment = {"sentiment_score": 1.0, "keyword_strength": 0.5}

        anomaly_type = detector._classify_anomaly(extreme_sentiment)
        assert anomaly_type == "extreme_sentiment"


class TestNewsMLManager:
    """测试ML管理器"""

    def test_initialization(self):
        """测试初始化"""
        manager = NewsMLManager()
        assert manager.sentiment_analyzer is not None
        assert manager.impact_predictor is not None
        assert manager.anomaly_detector is not None

    def test_process_news_pipeline(self):
        """测试完整处理管道"""
        manager = NewsMLManager()

        news_items = [
            {
                "title": "央行宣布降准0.5个百分点",
                "content": "中国人民银行今日宣布下调金融机构存款准备金率...",
                "type": "policy",
            },
            {
                "title": "科技股大幅上涨",
                "content": "今日科技板块整体上涨超过3%，主要受利好消息刺激...",
                "type": "market",
            },
        ]

        results = manager.process_news_pipeline(news_items)

        assert "analyzed_news" in results
        assert "anomalies" in results
        assert "policy_predictions" in results
        assert len(results["analyzed_news"]) == 2


class TestModelTrainer:
    """测试模型训练器"""

    def test_initialization(self):
        """测试初始化"""
        trainer = ModelTrainer()
        assert trainer.model_path is not None

    def test_generate_training_data(self):
        """测试训练数据生成"""
        trainer = ModelTrainer()
        generator = trainer.data_generator

        x_data, y_data = generator.generate_training_data(100)

        assert x_data.shape[0] == 100
        assert y_data.shape[0] == 100
        assert x_data.shape[1] == 10  # 特征数量
        assert 0 <= y_data.min() <= 1
        assert 0 <= y_data.max() <= 1

    def test_create_sequences(self):
        """测试序列创建"""
        trainer = ModelTrainer()

        x_data = np.random.randn(50, 10)
        y_data = np.random.rand(50)

        x_seq, y_seq = trainer._create_sequences(x_data, y_data, window_size=7)

        assert x_seq.shape[1] == 7  # 序列长度
        assert x_seq.shape[2] == 10  # 特征维度
        assert len(x_seq) == len(y_seq)


class TestIntegration:
    """集成测试"""

    def test_end_to_end_workflow(self):
        """测试端到端工作流"""
        # 创建测试数据
        test_news = [
            {
                "title": "重大政策发布",
                "content": "国务院发布重要政策，影响深远...",
                "type": "policy",
                "sentiment_score": 0.8,
                "keyword_strength": 0.9,
                "source_authority": 0.95,
            },
            {
                "title": "市场异常波动",
                "content": "股市出现大幅波动，交易量激增...",
                "type": "market",
                "sentiment_score": -0.7,
                "volume_anomaly": 5.0,
            },
        ]

        # 使用ML管理器处理
        manager = NewsMLManager()
        results = manager.process_news_pipeline(test_news)

        # 验证结果
        assert len(results["analyzed_news"]) == 2
        assert len(results["anomalies"]) >= 0  # 可能检测到异常
        assert len(results["policy_predictions"]) >= 0

        # 验证情感分析结果
        for news in results["analyzed_news"]:
            assert "bert_sentiment" in news
            assert "sentiment_confidence" in news


@pytest.fixture
def sample_news_data():
    """测试数据fixture"""
    return [
        {
            "title": f"测试新闻{i}",
            "content": f"这是测试内容{i}",
            "sentiment_score": np.random.uniform(-1, 1),
            "keyword_strength": np.random.uniform(0, 1),
            "type": "policy" if i % 2 == 0 else "market",
        }
        for i in range(10)
    ]


@pytest.mark.parametrize("device", ["cpu"])
def test_full_pipeline(device, sample_news_data):
    """测试完整管道"""
    manager = NewsMLManager()

    # 确保使用CPU测试
    manager.sentiment_analyzer.device = device

    results = manager.process_news_pipeline(sample_news_data)

    assert results is not None
    assert "analyzed_news" in results
    assert "anomalies" in results
    assert "policy_predictions" in results

    # 验证数据完整性
    assert len(results["analyzed_news"]) == len(sample_news_data)


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])

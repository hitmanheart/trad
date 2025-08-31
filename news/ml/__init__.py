"""
新闻政策机器学习模型集成包

包含以下核心模块：
1. sentiment_model: BERT情感分析模型
2. policy_impact_predictor: LSTM政策影响预测
3. anomaly_detector: 实时异常检测系统

使用示例：
    from news.ml import NewsMLManager

    manager = NewsMLManager()
    results = manager.process_news_pipeline(news_items)
"""

from .anomaly_detector import AnomalyAlertSystem, RealTimeAnomalyMonitor
from .policy_impact_predictor import PolicyImpactPredictor as LSTMPolicyPredictor
from .sentiment_model import NewsAnomalyDetector, NewsMLManager, NewsSentimentAnalyzer, PolicyImpactPredictor

__all__ = [
    "AnomalyAlertSystem",
    "LSTMPolicyPredictor",
    "NewsAnomalyDetector",
    "NewsMLManager",
    "NewsSentimentAnalyzer",
    "PolicyImpactPredictor",
    "RealTimeAnomalyMonitor",
]

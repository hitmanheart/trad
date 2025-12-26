"""新闻政策异常检测模型？实时异常事件预警系统？"""

import logging
from collections import deque
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NewsFeatureExtractor:
    """新闻特征提取器"""

    def __init__(self):
        self.feature_names = [
            "sentiment_score",
            "sentiment_volatility",
            "keyword_density",
            "news_frequency",
            "source_diversity",
            "time_clustering",
            "market_correlation",
            "volume_anomaly",
            "price_impact",
            "social_media_mentions",
        ]

    def extract_features(self, news_item: dict) -> np.ndarray:
        """提取单条新闻特征"""
        features = [
            news_item.get("sentiment_score", 0.0),
            news_item.get("sentiment_volatility", 0.0),
            news_item.get("keyword_density", 0.0),
            news_item.get("news_frequency", 1.0),
            news_item.get("source_diversity", 0.5),
            news_item.get("time_clustering", 0.0),
            news_item.get("market_correlation", 0.0),
            news_item.get("volume_anomaly", 0.0),
            news_item.get("price_impact", 0.0),
            news_item.get("social_media_mentions", 0.0),
        ]
        return np.array(features)

    def extract_batch_features(self, news_batch: list[dict]) -> np.ndarray:
        """批量提取特征"""
        return np.array([self.extract_features(news) for news in news_batch])


class NewsAnomalyDetector:
    """新闻异常检测器"""

    def __init__(self, contamination: float = 0.05, random_state: int = 42):
        self.contamination = contamination
        self.random_state = random_state
        self.isolation_forest = IsolationForest(
            contamination=self.contamination,
            random_state=self.random_state,
        )
        self.scaler = StandardScaler()
        self.pca = PCA(n_components=0.95)
        self.feature_extractor = NewsFeatureExtractor()
        self.history_buffer: deque[dict] = deque(maxlen=1000)
        self.is_fitted = False

    def fit(self, training_data: list[dict]) -> None:
        """训练异常检测模型"""
        if not training_data:
            return

        try:
            features = self.feature_extractor.extract_batch_features(training_data)
            features_scaled = self.scaler.fit_transform(features)
            features_pca = self.pca.fit_transform(features_scaled)
            self.isolation_forest.fit(features_pca)
            self.history_buffer.extend(training_data)
            self.is_fitted = True
            logger.info(f"异常检测模型训练完成，使用 {len(training_data)} 条数据")
        except Exception as e:
            logger.error(f"模型训练失败: {e}")

    def detect_anomalies(self, news_data: list[dict]) -> list[dict[str, Any]]:
        """检测异常新闻"""
        if not news_data or not self.is_fitted:
            return self._fallback_detection(news_data)

        try:
            features = self.feature_extractor.extract_batch_features(news_data)
            features_scaled = self.scaler.transform(features)
            features_pca = self.pca.transform(features_scaled)
            predictions = self.isolation_forest.predict(features_pca)
            anomaly_scores = self.isolation_forest.decision_function(features_pca)

            anomalies = []
            for i, (pred, score) in enumerate(zip(predictions, anomaly_scores, strict=False)):
                if pred == -1:
                    news = news_data[i]
                    anomaly_info = {
                        "news": news,
                        "anomaly_score": float(score),
                        "severity": self._calculate_severity(score),
                        "anomaly_type": self._classify_anomaly(news),
                        "detected_at": datetime.now().isoformat(),
                        "confidence": abs(score) / (abs(score) + 0.1),  # 简单置信度
                    }
                    anomalies.append(anomaly_info)

            self.history_buffer.extend(news_data)
            return anomalies
        except Exception as e:
            logger.error(f"异常检测失败: {e}")
            return self._fallback_detection(news_data)

    def _calculate_severity(self, anomaly_score: float) -> str:
        """计算异常严重程度"""
        if anomaly_score < -0.2:
            return "critical"
        if anomaly_score < -0.1:
            return "high"
        if anomaly_score < 0:
            return "medium"
        return "low"

    def _classify_anomaly(self, news_item: dict) -> str:
        """分类异常类型"""
        if (
            news_item.get("sentiment_score", 0.5) > 0.9
            or news_item.get("sentiment_score", 0.5) < 0.1
        ):
            return "extreme_sentiment"
        if news_item.get("keyword_density", 0) > 0.9:
            return "high_impact_keywords"
        if news_item.get("news_frequency", 1) > 10:
            return "frequency_spike"
        return "general_anomaly"

    def _fallback_detection(self, news_data: list[dict]) -> list[dict]:
        """后备检测方法"""
        anomalies = []
        for news in news_data:
            if news.get("sentiment_score", 0.5) > 0.8 or news.get("sentiment_score", 0.5) < 0.2:
                anomalies.append(
                    {
                        "news": news,
                        "anomaly_score": -0.5,
                        "severity": "medium",
                        "anomaly_type": "heuristic_sentiment",
                        "detected_at": datetime.now().isoformat(),
                        "confidence": 0.6,
                    },
                )
        return anomalies


class RealTimeAnomalyMonitor:
    """实时异常监控系统"""

    def __init__(self, window_size: int = 100, update_frequency: int = 60):
        self.window_size = window_size
        self.update_frequency = update_frequency
        self.detector = NewsAnomalyDetector()
        self.current_window: deque[dict] = deque(maxlen=window_size)
        self.anomaly_history: deque[dict[str, Any]] = deque(maxlen=1000)
        self.last_update = datetime.now()
        self.history_buffer: deque[dict] = deque(maxlen=window_size)

    def add_news(self, news_item: dict) -> dict | None:
        """添加新闻并检测异常"""
        self.current_window.append(news_item)

        if self._should_update_model():
            self.detector.fit(list(self.history_buffer))

        anomalies = self.detector.detect_anomalies([news_item])
        if anomalies:
            anomaly = anomalies[0]
            self.anomaly_history.append(anomaly)
            logger.warning(
                f"检测到异常: {anomaly['anomaly_type']}, "
                f"严重程度: {anomaly['severity']}, "
                f"置信度: {anomaly['confidence']:.2f}",
            )
            return anomaly
        return None

    def _should_update_model(self) -> bool:
        """判断是否需要更新模型"""
        now = datetime.now()
        if (now - self.last_update).total_seconds() >= self.update_frequency:
            self.last_update = now
            return True
        return False

    def get_recent_anomalies(self, hours: int = 1) -> list[dict]:
        """获取近期异常"""
        recent_anomalies = []
        threshold = datetime.now() - timedelta(hours=hours)
        for anomaly in self.anomaly_history:
            if datetime.fromisoformat(anomaly["detected_at"]) > threshold:
                recent_anomalies.append(anomaly)
        return recent_anomalies

    def get_anomaly_statistics(self) -> dict[str, Any]:
        """获取异常统计"""
        stats: dict[str, Any] = {
            "total_anomalies": len(self.anomaly_history),
            "anomaly_types": {},
            "severity_distribution": {},
        }
        for anomaly in self.anomaly_history:
            anomaly_type = anomaly.get("anomaly_type", "unknown")
            severity = anomaly.get("severity", "unknown")
            stats["anomaly_types"][anomaly_type] = stats["anomaly_types"].get(anomaly_type, 0) + 1
            stats["severity_distribution"][severity] = stats["severity_distribution"].get(severity, 0) + 1
        return stats


if __name__ == "__main__":
    # 生成测试数据
    test_data = []
    for i in range(100):
        news = {
            "id": i,
            "timestamp": datetime.now().isoformat(),
            "sentiment_score": np.random.normal(0.5, 0.2),
            "sentiment_volatility": np.random.exponential(0.1),
            "keyword_density": np.random.beta(2, 5),
            "news_frequency": np.random.poisson(3),
            "source_diversity": np.random.beta(5, 2),
            "time_clustering": np.random.exponential(1),
            "market_correlation": np.random.uniform(-0.5, 0.5),
            "volume_anomaly": np.random.exponential(1),
            "price_impact": np.random.normal(0, 0.02),
            "social_media_mentions": np.random.poisson(10),
        }
        test_data.append(news)

    # 添加一些异常数据
    for i in [10, 30, 50, 70, 90]:
        test_data[i]["sentiment_score"] = np.random.choice([0.01, 0.99])
        test_data[i]["keyword_density"] = 0.95
        test_data[i]["volume_anomaly"] = 5

    # 测试异常检测器
    detector = NewsAnomalyDetector()
    detector.fit(test_data)
    anomalies = detector.detect_anomalies(test_data)

    print(f"检测到 {len(anomalies)} 个异常")
    for anomaly in anomalies[:5]:
        print(
            f"类型: {anomaly['anomaly_type']}, "
            f"严重程度: {anomaly['severity']}, "
            f"分数: {anomaly['anomaly_score']:.3f}",
        )

    # 测试实时监控系统
    monitor = RealTimeAnomalyMonitor()
    monitor.detector.fit(test_data)
    for news in test_data[:20]:
        alert = monitor.add_news(news)
        if alert:
            print(f"实时异常: {alert['anomaly_type']}")

    # 获取统计信息
    stats = monitor.get_anomaly_statistics()
    print("\n异常统计:")
    print(f"总异常数: {stats['total_anomalies']}")
    print(f"异常类型分布: {stats['anomaly_types']}")
    print(f"严重程度分布: {stats['severity_distribution']}")

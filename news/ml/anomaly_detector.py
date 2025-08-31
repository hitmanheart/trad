"""
新闻政策异常检测模型
实时异常事件识别与预警系统
"""

import logging

from collections import deque
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import numpy as np

from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)


class NewsFeatureExtractor:
    """新闻特征提取器"""

    def __init__(self):
        self.feature_names = [
            "sentiment_score",  # 情感得分
            "sentiment_volatility",  # 情感波动
            "keyword_density",  # 关键词密度
            "news_frequency",  # 新闻频率
            "source_diversity",  # 来源多样性
            "time_clustering",  # 时间聚类
            "market_correlation",  # 市场相关性
            "volume_anomaly",  # 交易量异常
            "price_impact",  # 价格影响
            "social_media_mentions",  # 社交媒体提及
        ]

    def extract_features(self, news_item: Dict) -> np.ndarray:
        """提取单条新闻特征"""
        features = []

        # 基础特征
        features.append(news_item.get("sentiment_score", 0.0))
        features.append(news_item.get("sentiment_volatility", 0.0))
        features.append(news_item.get("keyword_density", 0.0))
        features.append(news_item.get("news_frequency", 1.0))
        features.append(news_item.get("source_diversity", 0.5))
        features.append(news_item.get("time_clustering", 0.0))
        features.append(news_item.get("market_correlation", 0.0))
        features.append(news_item.get("volume_anomaly", 0.0))
        features.append(news_item.get("price_impact", 0.0))
        features.append(news_item.get("social_media_mentions", 0.0))

        return np.array(features)

    def extract_batch_features(self, news_batch: List[Dict]) -> np.ndarray:
        """提取批次特征"""
        features = []
        for news in news_batch:
            features.append(self.extract_features(news))
        return np.array(features)


class NewsAnomalyDetector:
    """新闻异常检测器"""

    def __init__(self, contamination: float = 0.1, random_state: int = 42):
        self.contamination = contamination
        self.random_state = random_state

        # 初始化模型
        self.isolation_forest = IsolationForest(
            contamination=contamination, random_state=random_state, n_estimators=100, max_samples="auto"
        )

        self.scaler = StandardScaler()
        self.pca = PCA(n_components=0.95)  # 保留95%方差

        self.feature_extractor = NewsFeatureExtractor()

        # 历史数据缓存
        self.history_buffer = deque(maxlen=1000)
        self.is_fitted = False

    def fit(self, training_data: List[Dict]) -> None:
        """训练异常检测模型"""
        if not training_data:
            logger.warning("训练数据为空")
            return

        try:
            # 提取特征
            features = self.feature_extractor.extract_batch_features(training_data)

            # 标准化
            features_scaled = self.scaler.fit_transform(features)

            # PCA降维
            features_reduced = self.pca.fit_transform(features_scaled)

            # 训练Isolation Forest
            self.isolation_forest.fit(features_reduced)

            # 保存训练数据
            self.history_buffer.extend(training_data)
            self.is_fitted = True

            logger.info(f"异常检测模型训练完成，使用 {len(training_data)} 条数据")

        except Exception as e:
            logger.error(f"模型训练失败: {e}")

    def detect_anomalies(self, news_data: List[Dict]) -> List[Dict[str, any]]:
        """检测异常新闻"""
        if not news_data:
            return []

        try:
            # 提取特征
            features = self.feature_extractor.extract_batch_features(news_data)

            # 标准化
            features_scaled = self.scaler.transform(features)

            # PCA降维
            features_reduced = self.pca.transform(features_scaled)

            # 异常检测
            anomaly_scores = self.isolation_forest.decision_function(features_reduced)
            predictions = self.isolation_forest.predict(features_reduced)

            anomalies = []
            for _i, (news, score, pred) in enumerate(zip(news_data, anomaly_scores, predictions)):
                if pred == -1:  # 异常
                    anomaly_info = {
                        "news": news,
                        "anomaly_score": float(score),
                        "severity": self._calculate_severity(score),
                        "anomaly_type": self._classify_anomaly(news),
                        "detected_at": datetime.now().isoformat(),
                        "confidence": abs(score) / max(abs(anomaly_scores)) if len(anomaly_scores) > 1 else 0.5,
                    }
                    anomalies.append(anomaly_info)

            # 更新历史缓存
            self.history_buffer.extend(news_data)

            return anomalies

        except Exception as e:
            logger.error(f"异常检测失败: {e}")
            return self._fallback_detection(news_data)

    def _calculate_severity(self, anomaly_score: float) -> str:
        """计算异常严重程度"""
        severity_thresholds = {"low": -0.3, "medium": -0.5, "high": -0.7}

        if anomaly_score >= severity_thresholds["low"]:
            return "low"
        elif anomaly_score >= severity_thresholds["medium"]:
            return "medium"
        elif anomaly_score >= severity_thresholds["high"]:
            return "high"
        else:
            return "critical"

    def _classify_anomaly(self, news_item: Dict) -> str:
        """分类异常类型"""
        sentiment = news_item.get("sentiment_score", 0)
        keyword_strength = news_item.get("keyword_strength", 0)

        if abs(sentiment) > 0.8:
            return "extreme_sentiment"
        elif keyword_strength > 0.9:
            return "high_impact_keywords"
        elif news_item.get("news_frequency", 1) > 10:
            return "frequency_spike"
        elif news_item.get("source_diversity", 0) < 0.2:
            return "source_concentration"
        else:
            return "general_anomaly"

    def _fallback_detection(self, news_data: List[Dict]) -> List[Dict]:
        """回退检测方案"""
        anomalies = []

        for news in news_data:
            sentiment = news.get("sentiment_score", 0)
            keyword_strength = news.get("keyword_strength", 0)

            # 简单的启发式规则
            is_anomaly = abs(sentiment) > 0.9 or keyword_strength > 0.95 or news.get("volume_anomaly", 0) > 3.0

            if is_anomaly:
                anomalies.append(
                    {
                        "news": news,
                        "anomaly_score": -0.5,  # 固定分数
                        "severity": "medium",
                        "anomaly_type": "heuristic",
                        "detected_at": datetime.now().isoformat(),
                        "confidence": 0.6,
                    }
                )

        return anomalies


class RealTimeAnomalyMonitor:
    """实时异常监控器"""

    def __init__(self, window_size: int = 100, update_frequency: int = 60):
        self.window_size = window_size
        self.update_frequency = update_frequency  # 秒

        self.detector = NewsAnomalyDetector()
        self.current_window = deque(maxlen=window_size)
        self.anomaly_history = deque(maxlen=1000)

        self.last_update = datetime.now()

    def add_news(self, news_item: Dict) -> Optional[Dict]:
        """添加新闻并检测异常"""
        self.current_window.append(news_item)

        # 定期更新模型
        if self._should_update_model():
            self.detector.fit(list(self.current_window))

        # 检测异常
        anomalies = self.detector.detect_anomalies([news_item])

        if anomalies:
            anomaly = anomalies[0]
            self.anomaly_history.append(anomaly)

            logger.warning(
                f"检测到异常: {anomaly['anomaly_type']}, "
                f"严重程度: {anomaly['severity']}, "
                f"置信度: {anomaly['confidence']:.2f}"
            )

            return anomaly

        return None

    def _should_update_model(self) -> bool:
        """判断是否需要更新模型"""
        now = datetime.now()
        time_diff = (now - self.last_update).total_seconds()

        if time_diff >= self.update_frequency:
            self.last_update = now
            return True

        return False

    def get_recent_anomalies(self, hours: int = 1) -> List[Dict]:
        """获取最近异常"""
        cutoff_time = datetime.now() - timedelta(hours=hours)

        recent_anomalies = []
        for anomaly in self.anomaly_history:
            detected_at = datetime.fromisoformat(anomaly["detected_at"])
            if detected_at >= cutoff_time:
                recent_anomalies.append(anomaly)

        return recent_anomalies

    def get_anomaly_statistics(self) -> Dict[str, any]:
        """获取异常统计"""
        stats = {
            "total_anomalies": len(self.anomaly_history),
            "anomaly_types": {},
            "severity_distribution": {},
            "recent_trend": [],
        }

        # 按类型统计
        for anomaly in self.anomaly_history:
            anomaly_type = anomaly["anomaly_type"]
            stats["anomaly_types"][anomaly_type] = stats["anomaly_types"].get(anomaly_type, 0) + 1

            severity = anomaly["severity"]
            stats["severity_distribution"][severity] = stats["severity_distribution"].get(severity, 0) + 1

        # 时间趋势 (最近24小时)
        now = datetime.now()
        hourly_counts = [0] * 24

        for anomaly in self.anomaly_history:
            detected_at = datetime.fromisoformat(anomaly["detected_at"])
            hours_ago = int((now - detected_at).total_seconds() / 3600)
            if hours_ago < 24:
                hourly_counts[hours_ago] += 1

        stats["recent_trend"] = hourly_counts[::-1]  # 反转，最近的在前面

        return stats


class AnomalyAlertSystem:
    """异常预警系统"""

    def __init__(self):
        self.monitor = RealTimeAnomalyMonitor()
        self.alert_thresholds = {"critical": 1, "high": 3, "medium": 5}

    def process_news_stream(self, news_stream: List[Dict]) -> Dict[str, any]:
        """处理新闻流"""
        alerts = []
        processed_count = 0

        for news in news_stream:
            anomaly = self.monitor.add_news(news)
            if anomaly:
                alerts.append(anomaly)
            processed_count += 1

        # 检查预警条件
        active_alerts = self._check_alert_conditions(alerts)

        return {
            "processed_count": processed_count,
            "alerts": alerts,
            "active_alerts": active_alerts,
            "statistics": self.monitor.get_anomaly_statistics(),
        }

    def _check_alert_conditions(self, new_alerts: List[Dict]) -> List[Dict]:
        """检查预警条件"""
        active_alerts = []

        # 按严重程度分组
        severity_counts = {}
        for alert in new_alerts:
            severity = alert["severity"]
            severity_counts[severity] = severity_counts.get(severity, 0) + 1

        # 检查阈值
        for severity, count in severity_counts.items():
            threshold = self.alert_thresholds.get(severity, 999)
            if count >= threshold:
                active_alerts.append(
                    {
                        "type": "threshold_exceeded",
                        "severity": severity,
                        "count": count,
                        "threshold": threshold,
                        "timestamp": datetime.now().isoformat(),
                    }
                )

        return active_alerts


if __name__ == "__main__":
    # 测试异常检测系统

    # 生成测试数据
    test_data = []
    for i in range(100):
        news = {
            "sentiment_score": np.random.normal(0, 0.3),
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

        # 添加一些异常
        if i % 10 == 0:
            news["sentiment_score"] = np.random.choice([-1, 1])
            news["keyword_density"] = 0.9
            news["volume_anomaly"] = 5

        test_data.append(news)

    # 测试异常检测
    detector = NewsAnomalyDetector()
    detector.fit(test_data)

    anomalies = detector.detect_anomalies(test_data)

    print(f"检测到 {len(anomalies)} 个异常")
    for anomaly in anomalies[:5]:  # 显示前5个
        print(f"类型: {anomaly['anomaly_type']}, 严重程度: {anomaly['severity']}, 分数: {anomaly['anomaly_score']:.3f}")

    # 测试实时监控系统
    monitor = RealTimeAnomalyMonitor()

    # 模拟实时数据流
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

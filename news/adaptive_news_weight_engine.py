"""
新闻政策自适应权重引擎
基于贝叶斯更新和效果反馈的动态权重调整系统

核心功能：
1. 贝叶斯权重更新：基于预测效果动态调整来源权重
2. 多时间窗口训练：协调新闻/政策与股票的不同训练周期
3. 实时触发机制：重大事件即时响应
4. 效果反馈闭环：基于实际表现持续优化
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger

# from . import news_audit_trail # Assuming this exists

# Default configuration for the engine
DEFAULT_CONFIG = {
    "data_dir": "data/news_weights",
    "alpha": 0.5,  # Learning rate for Bayesian update
    "beta": 1.0,  # Confidence parameter
    "default_weight": 0.5,
    "min_weight": 0.1,
    "max_weight": 1.0,
    "smoothing_factor": 0.1,  # For exponential smoothing
    "performance_window": 30,  # days
    "anomaly_threshold": 0.3,  # Max weight change
}


@dataclass
class WeightUpdateRecord:
    """权重更新记录"""

    source: str
    old_weight: float
    new_weight: float
    update_time: datetime
    reason: str


@dataclass
class TrainingTrigger:
    """训练触发记录"""

    trigger_time: datetime
    trigger_type: str  # e.g., 'scheduled', 'event_driven'
    details: dict[str, Any] = field(default_factory=dict)


class AdaptiveNewsWeightEngine:
    """
    新闻政策自适应权重引擎

    核心算法：
    1. 贝叶斯更新：P(weight|performance) ∝ P(performance|weight) * P(weight)
    2. 滑动窗口：基于最近N天的预测效果
    3. 异常检测：识别权重异常波动
    4. 防过拟合：权重变化平滑和边界控制
    """

    def __init__(self, config: dict | None = None):
        self.config = {**DEFAULT_CONFIG, **(config or {})}
        self.data_dir = Path(self.config["data_dir"])
        self.weights_file = self.data_dir / "source_weights.json"
        self.history_file = self.data_dir / "update_history.jsonl"
        self.weights = self._load_weights()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        logger.info("自适应新闻权重引擎已初始化。")

    def _load_weights(self) -> dict[str, float]:
        """加载权重文件，如果不存在则创建。"""
        if not self.weights_file.exists():
            logger.warning(f"权重文件 {self.weights_file} 不存在，将使用默认权重。")
            return {}
        try:
            with open(self.weights_file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"加载权重文件失败: {e}，将使用默认权重。")
            return {}

    def _save_weights(self):
        """保存当前权重到文件。"""
        try:
            with open(self.weights_file, "w", encoding="utf-8") as f:
                json.dump(self.weights, f, indent=4, ensure_ascii=False)
        except OSError as e:
            logger.error(f"保存权重文件失败: {e}")

    def get_weight(self, source: str) -> float:
        """获取指定来源的权重，如果不存在则返回默认值。"""
        return self.weights.get(source, self.config["default_weight"])

    def update_weights_from_performance(self, performance_data: pd.DataFrame):
        """
        根据策略表现数据批量更新权重。
        performance_data: DataFrame, 包含 ['source', 'prediction_outcome', 'timestamp']
                          prediction_outcome: 1 for correct, 0 for incorrect
        """
        logger.info("开始根据策略表现更新新闻来源权重...")
        performance_data = performance_data[
            performance_data["timestamp"]
            >= datetime.utcnow() - timedelta(days=self.config["performance_window"])
        ]

        if performance_data.empty:
            logger.warning("在指定时间窗口内无表现数据，跳过权重更新。")
            return

        # Group by source and calculate performance metrics
        source_performance = (
            performance_data.groupby("source")["prediction_outcome"]
            .agg(["sum", "count"])
            .reset_index()
        )
        source_performance.columns = ["source", "successes", "total"]

        updated_sources = []
        for _, row in source_performance.iterrows():
            source = row["source"]
            successes = row["successes"]
            total = row["total"]

            if total == 0:
                continue

            # Bayesian update logic
            # Prior belief (current weight)
            prior_alpha = self.get_weight(source) * self.config["beta"]
            prior_beta = (1 - self.get_weight(source)) * self.config["beta"]

            # Posterior belief after observing new data
            posterior_alpha = prior_alpha + successes
            posterior_beta = prior_beta + (total - successes)

            # New weight is the mean of the posterior Beta distribution
            new_weight = posterior_alpha / (posterior_alpha + posterior_beta)

            old_weight = self.get_weight(source)

            # Apply smoothing and bounds
            smoothed_weight = (1 - self.config["smoothing_factor"]) * old_weight + self.config[
                "smoothing_factor"
            ] * new_weight
            final_weight = np.clip(
                smoothed_weight, self.config["min_weight"], self.config["max_weight"]
            )

            # Anomaly detection
            if abs(final_weight - old_weight) > self.config["anomaly_threshold"]:
                logger.warning(
                    f"来源 '{source}' 的权重变化异常: "
                    f"{old_weight:.3f} -> {final_weight:.3f}。将限制本次更新幅度。"
                )
                final_weight = (
                    old_weight
                    + np.sign(final_weight - old_weight) * self.config["anomaly_threshold"]
                )
                final_weight = np.clip(
                    final_weight, self.config["min_weight"], self.config["max_weight"]
                )

            if final_weight != old_weight:
                self.weights[source] = final_weight
                record = WeightUpdateRecord(
                    source=source,
                    old_weight=old_weight,
                    new_weight=final_weight,
                    update_time=datetime.utcnow(),
                    reason=f"Performance update: {successes}/{total} successes.",
                )
                self._log_update(record)
                updated_sources.append(source)

        if updated_sources:
            self._save_weights()
            logger.info(f"权重更新完成。已更新来源: {', '.join(updated_sources)}")
        else:
            logger.info("没有来源的权重需要更新。")

    def _log_update(self, record: WeightUpdateRecord):
        """记录权重更新历史。"""
        try:
            with open(self.history_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record.__dict__, default=str) + """\n""")
        except OSError as e:
            logger.error(f"记录权重更新历史失败: {e}")

    def trigger_training(self, trigger_type: str, details: dict | None = None):
        """
        触发一次训练或权重再评估。
        """
        trigger_record = TrainingTrigger(
            trigger_time=datetime.utcnow(), trigger_type=trigger_type, details=details or {}
        )
        logger.info(f"训练已触发: {trigger_record}")
        # In a real scenario, this would publish an event or call another service
        # For now, we just log it.
        # Example: self.event_publisher.publish('training_triggered', trigger_record)

    def get_all_weights(self) -> dict[str, float]:
        """返回所有来源的当前权重。"""
        return self.weights.copy()

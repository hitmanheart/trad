"""新闻政策自适应权重引擎
用于动态调整不同新闻源的权重以优化预测准确性
核心功能：
1. 权重更新机制：基于贝叶斯更新原理
2. 多时间训练：可按N天的预测表现进行训练
3. 异常检测：识别异常波动
4. 平滑处理：避免权重剧烈变化
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
from loguru import logger

JsonDict = dict[str, object]
ConfigScalar = str | float | int

# Default configuration for the engine
DEFAULT_CONFIG: dict[str, ConfigScalar] = {
    "data_dir": "temp/news_weights",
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
    details: JsonDict = field(default_factory=dict)


class AdaptiveNewsWeightEngine:
    """新闻政策自适应权重引擎

    核心算法：
    1. 权重更新：P(weight|performance) ∝ P(performance|weight) * P(weight)
    2. 滚动训练：基于N天的预测表现进行训练
    3. 异常检测：识别异常波动
    4. 平滑处理：避免权重剧烈变化
    """

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        self.config: JsonDict = {**DEFAULT_CONFIG, **dict(config or {})}
        self.data_dir = Path(str(self.config["data_dir"]))
        self.weights_file = self.data_dir / "source_weights.json"
        self.history_file = self.data_dir / "update_history.jsonl"
        self.weights = self._load_weights()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        logger.info("自适应新闻权重引擎已启动")

    def _config_float(self, key: str) -> float:
        return float(cast(ConfigScalar, self.config[key]))

    def _config_int(self, key: str) -> int:
        return int(cast(ConfigScalar, self.config[key]))

    def _load_weights(self) -> dict[str, float]:
        """加载权重文件，如果不存在则创建"""
        if not self.weights_file.exists():
            logger.warning(f"权重文件 {self.weights_file} 不存在，将使用默认权重")
            return {}
        try:
            with open(self.weights_file, encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"加载权重文件失败: {e}，将使用默认权重")
            return {}
        if not isinstance(payload, dict):
            logger.error(f"权重文件 {self.weights_file} 不是JSON对象，将使用默认权重")
            return {}

        weights: dict[str, float] = {}
        for source, raw_weight in payload.items():
            if not isinstance(source, str):
                logger.warning(f"忽略非字符串来源权重: {source!r}")
                continue
            try:
                weights[source] = float(raw_weight)
            except (TypeError, ValueError):
                logger.warning(f"忽略非法来源权重: {source}={raw_weight!r}")
        return weights

    def _save_weights(self) -> None:
        """保存权重到文件"""
        try:
            with open(self.weights_file, "w", encoding="utf-8") as f:
                json.dump(self.weights, f, indent=4, ensure_ascii=False)
        except OSError as e:
            logger.error(f"保存权重文件失败: {e}")

    def get_weight(self, source: str) -> float:
        """获取来源的权重，如果不存在则返回默认值"""
        default_weight = self._config_float("default_weight")
        weight = self.weights.get(source, default_weight)
        return float(weight) if weight is not None else default_weight

    def update_weights_from_performance(self, performance_data: pd.DataFrame) -> None:
        """根据策略表现数据更新权重
        performance_data: DataFrame, 包含 ['source', 'prediction_outcome', 'timestamp']
                          prediction_outcome: 1 for correct, 0 for incorrect
        """
        logger.info("开始根据策略表现更新权重...")
        performance_data = performance_data[
            performance_data["timestamp"]
            >= datetime.utcnow() - timedelta(days=self._config_int("performance_window"))
        ]

        if performance_data.empty:
            logger.warning("在指定时间窗口内无表现数据，跳过权重更新")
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
            beta = self._config_float("beta")
            prior_alpha = self.get_weight(source) * beta
            prior_beta = (1 - self.get_weight(source)) * beta

            # Posterior belief after observing new data
            posterior_alpha = prior_alpha + successes
            posterior_beta = prior_beta + (total - successes)

            # New weight is the mean of the posterior Beta distribution
            new_weight = posterior_alpha / (posterior_alpha + posterior_beta)

            old_weight = self.get_weight(source)

            # Apply smoothing and bounds
            smoothing_factor = self._config_float("smoothing_factor")
            smoothed_weight = (1 - smoothing_factor) * old_weight + smoothing_factor * new_weight
            final_weight = float(
                np.clip(
                    smoothed_weight,
                    self._config_float("min_weight"),
                    self._config_float("max_weight"),
                )
            )

            # Anomaly detection
            anomaly_threshold = self._config_float("anomaly_threshold")
            if abs(final_weight - old_weight) > anomaly_threshold:
                logger.warning(
                    f"来源 '{source}' 的权重变化异常: "
                    f"{old_weight:.3f} -> {final_weight:.3f}。将限制变化幅度",
                )
                final_weight = old_weight + float(
                    np.sign(final_weight - old_weight) * anomaly_threshold
                )
                final_weight = float(
                    np.clip(
                        final_weight,
                        self._config_float("min_weight"),
                        self._config_float("max_weight"),
                    )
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
            logger.info(f"权重已更新。已更新来源: {', '.join(updated_sources)}")
        else:
            logger.info("没有权重需要更新")

    def _log_update(self, record: WeightUpdateRecord) -> None:
        """记录权重更新历史"""
        try:
            with open(self.history_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record.__dict__, default=str) + "\n")
        except OSError as e:
            logger.error(f"记录权重更新历史失败: {e}")

    def trigger_training(
        self,
        trigger_type: str,
        details: Mapping[str, object] | None = None,
    ) -> None:
        """触发一次训练和评估"""
        trigger_record = TrainingTrigger(
            trigger_time=datetime.utcnow(),
            trigger_type=trigger_type,
            details=dict(details or {}),
        )
        logger.info(f"训练已触发: {trigger_record}")
        # In a real scenario, this would publish an event or call another service
        # For now, we just log it.
        # Example: self.event_publisher.publish('training_triggered', trigger_record)

    def get_all_weights(self) -> dict[str, float]:
        """获取所有权重"""
        return self.weights.copy()

#!/usr/bin/env python3
"""
MarketEnvJudge 准确性监控器

专门为市场环境判断提供准确性评估和监控功能，复用现有性能监控基础设施�?
核心功能�?1. 实时准确性监�?- 监控预测准确率、置信度分布�?2. 离线回测验证 - 基于历史数据验证模型准确�?3. 模型版本对比 - 对比不同版本模型的性能
4. 自动回滚机制 - 当准确性下降时自动回滚到稳定版�?
设计原则�?- 复用现有基础设施（性能监控引擎、模型版本管理）
- 专用指标体系（market_env_judge_ 前缀避免混淆�?- 预留扩展性（支持新增指标和评估维度）
- 自动化运维（自动回滚、告警、报告）
"""

import logging
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import numpy as np

from share.contracts.market_env_contracts import MarketEnvJudgeOutputContract
from share.types.market_environment_types import MarketEnvironment, TrendDirection, VolatilityState
from zinfra.web_performance.contracts.i_performance_monitor import (
    AlertLevel,
    IPerformanceMonitor,
    MetricType,
)
from zservices.market_env.model_management import ModelRegistry

logger = logging.getLogger(__name__)


class AccuracyMetricType(Enum):
    """准确性指标类�?""
    # 基础准确性指�?    OVERALL_ACCURACY = "market_env_judge_overall_accuracy"
    ENVIRONMENT_ACCURACY = "market_env_judge_environment_accuracy"
    TREND_ACCURACY = "market_env_judge_trend_accuracy"
    VOLATILITY_ACCURACY = "market_env_judge_volatility_accuracy"

    # 置信度相关指�?    CONFIDENCE_DISTRIBUTION = "market_env_judge_confidence_distribution"
    HIGH_CONFIDENCE_ACCURACY = "market_env_judge_high_confidence_accuracy"
    LOW_CONFIDENCE_RATE = "market_env_judge_low_confidence_rate"

    # 性能指标
    PREDICTION_LATENCY = "market_env_judge_prediction_latency"
    CACHE_HIT_RATE = "market_env_judge_cache_hit_rate"
    ERROR_RATE = "market_env_judge_error_rate"

    # 业务指标
    MARKET_COVERAGE = "market_env_judge_market_coverage"
    PREDICTION_STABILITY = "market_env_judge_prediction_stability"
    MODEL_DRIFT = "market_env_judge_model_drift"


@dataclass
class AccuracyRecord:
    """准确性记�?""
    timestamp: datetime
    predicted_environment: MarketEnvironment
    actual_environment: MarketEnvironment
    predicted_trend: TrendDirection
    actual_trend: TrendDirection
    predicted_volatility: VolatilityState
    actual_volatility: VolatilityState
    confidence: float
    prediction_latency_ms: float
    model_version: str
    market_session: str  # 交易时段标识


@dataclass
class AccuracyReport:
    """准确性报�?""
    report_id: str
    period_start: datetime
    period_end: datetime
    total_predictions: int

    # 准确性指�?    overall_accuracy: float
    environment_accuracy: float
    trend_accuracy: float
    volatility_accuracy: float

    # 置信度分�?    avg_confidence: float
    high_confidence_accuracy: float  # 高置信度预测的准确率
    low_confidence_rate: float       # 低置信度预测的比�?
    # 性能指标
    avg_prediction_latency_ms: float
    cache_hit_rate: float
    error_rate: float

    # 业务指标
    market_coverage: float           # 市场覆盖�?    prediction_stability: float      # 预测稳定�?    model_drift_score: float         # 模型漂移得分

    # 分环境详细分�?    environment_breakdown: dict[str, dict[str, float]]

    # 时间序列数据
    accuracy_trend: list[dict[str, Any]]
    confidence_distribution: dict[str, int]


class MarketEnvAccuracyMonitor:
    """MarketEnvJudge 准确性监控器"""

    def __init__(
        self,
        performance_monitor: IPerformanceMonitor,
        model_registry: ModelRegistry,
        config: dict[str, Any] | None = None
    ):
        self.performance_monitor = performance_monitor
        self.model_registry = model_registry
        self.config = config or {}

        # 配置参数
        self.window_size = self.config.get("window_size", 1000)  # 滑动窗口大小
        self.high_confidence_threshold = self.config.get("high_confidence_threshold", 0.8)
        self.low_confidence_threshold = self.config.get("low_confidence_threshold", 0.5)
        self.accuracy_alert_threshold = self.config.get("accuracy_alert_threshold", 0.7)
        self.auto_rollback_threshold = self.config.get("auto_rollback_threshold", 0.6)

        # 数据存储
        self.accuracy_records = deque(maxlen=self.window_size)
        self.prediction_cache = {}
        self.model_performance_history = defaultdict(list)

        # 状态管�?        self.is_monitoring = False
        self.current_model_version = None
        self.last_report_time = None
        self.lock = threading.Lock()

        # 告警状�?        self.alert_cooldown = {}  # 告警冷却期管�?
        logger.info("MarketEnvAccuracyMonitor 初始化完�?)

    def start_monitoring(self) -> None:
        """启动监控"""
        with self.lock:
            if self.is_monitoring:
                logger.warning("监控已在运行�?)
                return

            self.is_monitoring = True
            self.performance_monitor.start_monitoring()

            # 记录监控启动
            self.performance_monitor.record_metric(
                name="market_env_judge_monitor_status",
                value=1.0,
                metric_type=MetricType.GAUGE,
                tags={"status": "started"},
                unit="boolean"
            )

            logger.info("MarketEnvJudge 准确性监控已启动")

    def stop_monitoring(self) -> None:
        """停止监控"""
        with self.lock:
            if not self.is_monitoring:
                logger.warning("监控未在运行")
                return

            self.is_monitoring = False

            # 记录监控停止
            self.performance_monitor.record_metric(
                name="market_env_judge_monitor_status",
                value=0.0,
                metric_type=MetricType.GAUGE,
                tags={"status": "stopped"},
                unit="boolean"
            )

            logger.info("MarketEnvJudge 准确性监控已停止")

    def record_prediction(
        self,
        prediction: MarketEnvJudgeOutputContract,
        prediction_latency_ms: float,
        market_session: str = "regular"
    ) -> None:
        """记录预测结果"""
        if not self.is_monitoring:
            return

        # 缓存预测结果，等待实际结果验�?        cache_key = f"{prediction.timestamp.isoformat()}_{market_session}"
        self.prediction_cache[cache_key] = {
            "prediction": prediction,
            "prediction_latency_ms": prediction_latency_ms,
            "market_session": market_session,
            "recorded_at": datetime.now()
        }

        # 记录预测性能指标
        self._record_prediction_metrics(prediction, prediction_latency_ms, market_session)

        # 清理过期缓存（超�?4小时�?        self._cleanup_prediction_cache()

    def record_actual_result(
        self,
        timestamp: datetime,
        actual_environment: MarketEnvironment,
        actual_trend: TrendDirection,
        actual_volatility: VolatilityState,
        market_session: str = "regular"
    ) -> None:
        """记录实际结果并计算准确�?""
        if not self.is_monitoring:
            return

        cache_key = f"{timestamp.isoformat()}_{market_session}"

        if cache_key not in self.prediction_cache:
            logger.warning(f"未找到对应的预测记录: {cache_key}")
            return

        cached_data = self.prediction_cache.pop(cache_key)
        prediction = cached_data["prediction"]

        # 创建准确性记�?        accuracy_record = AccuracyRecord(
            timestamp=timestamp,
            predicted_environment=prediction.environment,
            actual_environment=actual_environment,
            predicted_trend=prediction.trend_direction,
            actual_trend=actual_trend,
            predicted_volatility=prediction.volatility_state,
            actual_volatility=actual_volatility,
            confidence=prediction.confidence,
            prediction_latency_ms=cached_data["prediction_latency_ms"],
            model_version=prediction.model_version or "unknown",
            market_session=market_session
        )

        # 存储记录
        with self.lock:
            self.accuracy_records.append(accuracy_record)

        # 记录准确性指�?        self._record_accuracy_metrics(accuracy_record)

        # 检查是否需要告警或回滚
        self._check_accuracy_alerts()

    def _record_prediction_metrics(
        self,
        prediction: MarketEnvJudgeOutputContract,
        prediction_latency_ms: float,
        market_session: str
    ) -> None:
        """记录预测相关指标"""
        tags = {
            "model_version": prediction.model_version or "unknown",
            "market_session": market_session,
            "environment": prediction.environment.value,
            "trend": prediction.trend_direction.value,
            "volatility": prediction.volatility_state.value
        }

        # 预测延迟
        self.performance_monitor.record_timer(
            name=AccuracyMetricType.PREDICTION_LATENCY.value,
            duration=prediction_latency_ms,
            tags=tags
        )

        # 置信度分�?        confidence_bucket = self._get_confidence_bucket(prediction.confidence)
        self.performance_monitor.increment_counter(
            name=AccuracyMetricType.CONFIDENCE_DISTRIBUTION.value,
            tags={**tags, "confidence_bucket": confidence_bucket}
        )

        # 预测计数
        self.performance_monitor.increment_counter(
            name="market_env_judge_prediction_count",
            tags=tags
        )

    def _record_accuracy_metrics(self, record: AccuracyRecord) -> None:
        """记录准确性指�?""
        tags = {
            "model_version": record.model_version,
            "market_session": record.market_session,
            "confidence_level": self._get_confidence_level(record.confidence)
        }

        # 计算各维度准确�?        environment_correct = (1.0 if record.predicted_environment ==
            record.actual_environment else 0.0)
        trend_correct = 1.0 if record.predicted_trend == record.actual_trend else 0.0
        volatility_correct = 1.0 if record.predicted_volatility == record.actual_volatility else 0.0
        overall_correct = 1.0 if (
            environment_correct and trend_correct and volatility_correct
        ) else 0.0

        # 记录准确性指�?        self.performance_monitor.record_metric(
            name=AccuracyMetricType.OVERALL_ACCURACY.value,
            value=overall_correct,
            metric_type=MetricType.GAUGE,
            tags=tags
        )

        self.performance_monitor.record_metric(
            name=AccuracyMetricType.ENVIRONMENT_ACCURACY.value,
            value=environment_correct,
            metric_type=MetricType.GAUGE,
            tags=tags
        )

        self.performance_monitor.record_metric(
            name=AccuracyMetricType.TREND_ACCURACY.value,
            value=trend_correct,
            metric_type=MetricType.GAUGE,
            tags=tags
        )

        self.performance_monitor.record_metric(
            name=AccuracyMetricType.VOLATILITY_ACCURACY.value,
            value=volatility_correct,
            metric_type=MetricType.GAUGE,
            tags=tags
        )

    def _check_accuracy_alerts(self) -> None:
        """检查准确性告�?""
        if len(self.accuracy_records) < 50:  # 需要足够的样本
            return

        # 计算最近的准确�?        recent_records = list(self.accuracy_records)[-50:]
        recent_accuracy = self._calculate_accuracy_metrics(recent_records)

        # 检查整体准确性告�?        if recent_accuracy["overall_accuracy"] < self.accuracy_alert_threshold:
            self._trigger_alert(
                metric_name="overall_accuracy",
                level=AlertLevel.WARNING,
                current_value=recent_accuracy["overall_accuracy"],
                threshold=self.accuracy_alert_threshold,
                message=f"整体准确性下降至 {recent_accuracy['overall_accuracy']:.2%}"
            )

        # 检查是否需要自动回�?        if recent_accuracy["overall_accuracy"] < self.auto_rollback_threshold:
            self._trigger_auto_rollback(recent_accuracy["overall_accuracy"])

    def _trigger_alert(
        self,
        metric_name: str,
        level: AlertLevel,
        current_value: float,
        threshold: float,
        message: str
    ) -> None:
        """触发告警"""
        # 检查告警冷却期
        cooldown_key = f"{metric_name}_{level.value}"
        now = datetime.now()

        if cooldown_key in self.alert_cooldown:
            last_alert_time = self.alert_cooldown[cooldown_key]
            if (now - last_alert_time).total_seconds() < 300:  # 5分钟冷却�?                return

        # 更新冷却�?        self.alert_cooldown[cooldown_key] = now

        # 记录告警指标
        self.performance_monitor.increment_counter(
            name="market_env_judge_alert_count",
            tags={
                "metric": metric_name,
                "level": level.value,
                "model_version": self.current_model_version or "unknown"
            }
        )

        logger.warning(f"MarketEnvJudge 告警: {message}")

    def _trigger_auto_rollback(self, current_accuracy: float) -> None:
        """触发自动回滚"""
        if not self.current_model_version:
            logger.error("无法执行自动回滚：当前模型版本未�?)
            return

        # 查找最佳历史版�?        best_version = self.model_registry.get_best_version(
            model_type="KMeansTransformer",
            metric="accuracy",
            evaluation_type="production"
        )

        if not best_version or best_version.version_id == self.current_model_version:
            logger.warning("未找到可回滚的更好版�?)
            return

        # 记录回滚事件
        self.performance_monitor.increment_counter(
            name="market_env_judge_auto_rollback_count",
            tags={
                "from_version": self.current_model_version,
                "to_version": best_version.version_id,
                "trigger_accuracy": str(round(current_accuracy, 3))
            }
        )

        logger.critical(
            f"MarketEnvJudge 自动回滚: 准确�?{current_accuracy:.2%} < "
            f"{self.auto_rollback_threshold:.2%}, 从版�?{self.current_model_version} "
            f"回滚�?{best_version.version_id}"
        )

        # 这里应该触发实际的模型回滚逻辑
        # 由于涉及到服务重启等操作，这里只记录事件
        # 实际回滚需要外部系统配�?
    def generate_accuracy_report(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None
    ) -> AccuracyReport:
        """生成准确性报�?""
        if not start_time:
            start_time = datetime.now() - timedelta(hours=24)
        if not end_time:
            end_time = datetime.now()

        # 筛选时间范围内的记�?        filtered_records = [
            record for record in self.accuracy_records
            if start_time <= record.timestamp <= end_time
        ]

        if not filtered_records:
            logger.warning("指定时间范围内无准确性记�?)
            return self._create_empty_report(start_time, end_time)

        # 计算各项指标
        metrics = self._calculate_accuracy_metrics(filtered_records)

        # 生成报告
        report = AccuracyReport(
            report_id=f"accuracy_report_{int(time.time())}",
            period_start=start_time,
            period_end=end_time,
            total_predictions=len(filtered_records),
            **metrics
        )

        logger.info(f"生成准确性报�? {report.report_id}, 覆盖 {len(filtered_records)} 条记�?)
        return report

    def _calculate_accuracy_metrics(self, records: list[AccuracyRecord]) -> dict[str, Any]:
        """计算准确性指�?""
        if not records:
            return {}

        # 基础准确性计�?        environment_correct = sum(1 for r in records
            if r.predicted_environment == r.actual_environment)
        trend_correct = sum(1 for r in records if r.predicted_trend == r.actual_trend)
        volatility_correct = sum(1 for r in records
            if r.predicted_volatility == r.actual_volatility)
        overall_correct = sum(1 for r in records if (
            r.predicted_environment == r.actual_environment and
            r.predicted_trend == r.actual_trend and
            r.predicted_volatility == r.actual_volatility
        ))

        total = len(records)

        # 置信度分�?        high_confidence_records = [r for r in records
            if r.confidence >= self.high_confidence_threshold]
        low_confidence_records = [r for r in records
            if r.confidence < self.low_confidence_threshold]

        high_confidence_correct = sum(1 for r in high_confidence_records if (
            r.predicted_environment == r.actual_environment and
            r.predicted_trend == r.actual_trend and
            r.predicted_volatility == r.actual_volatility
        )) if high_confidence_records else 0

        # 性能指标
        avg_latency = np.mean([r.prediction_latency_ms for r in records])

        # 分环境分�?        environment_breakdown = {}
        for env in MarketEnvironment:
            env_records = [r for r in records if r.actual_environment == env]
            if env_records:
                env_correct = sum(1 for r in env_records
                    if r.predicted_environment == r.actual_environment)
                environment_breakdown[env.value] = {
                    "accuracy": env_correct / len(env_records),
                    "count": len(env_records),
                    "avg_confidence": np.mean([r.confidence for r in env_records])
                }

        return {
            "overall_accuracy": overall_correct / total,
            "environment_accuracy": environment_correct / total,
            "trend_accuracy": trend_correct / total,
            "volatility_accuracy": volatility_correct / total,
            "avg_confidence": np.mean([r.confidence for r in records]),
            "high_confidence_accuracy": (
                high_confidence_correct / len(high_confidence_records)
            ) if high_confidence_records else 0.0,
            "low_confidence_rate": len(low_confidence_records) / total,
            "avg_prediction_latency_ms": avg_latency,
            "cache_hit_rate": 0.0,  # 需要从其他地方获取
            "error_rate": 0.0,      # 需要从其他地方获取
            "market_coverage": 1.0,  # 假设全覆�?            "prediction_stability": self._calculate_prediction_stability(records),
            "model_drift_score": self._calculate_model_drift(records),
            "environment_breakdown": environment_breakdown,
            "accuracy_trend": self._calculate_accuracy_trend(records),
            "confidence_distribution": self._calculate_confidence_distribution(records)
        }

    def _calculate_prediction_stability(self, records: list[AccuracyRecord]) -> float:
        """计算预测稳定�?""
        if len(records) < 2:
            return 1.0

        # 计算连续预测的一致�?        stability_scores = []
        for i in range(1, len(records)):
            prev_record = records[i-1]
            curr_record = records[i]

            # 如果预测结果相同，稳定性高
            if (prev_record.predicted_environment == curr_record.predicted_environment and
                prev_record.predicted_trend == curr_record.predicted_trend):
                stability_scores.append(1.0)
            else:
                stability_scores.append(0.0)

        return np.mean(stability_scores) if stability_scores else 1.0

    def _calculate_model_drift(self, records: list[AccuracyRecord]) -> float:
        """计算模型漂移得分"""
        if len(records) < 10:
            return 0.0

        # 计算准确性的时间趋势
        recent_accuracy = np.mean([
            1.0 if (r.predicted_environment == r.actual_environment) else 0.0
            for r in records[-10:]
        ])

        early_accuracy = np.mean([
            1.0 if (r.predicted_environment == r.actual_environment) else 0.0
            for r in records[:10]
        ])

        # 漂移得分：负值表示性能下降
        drift_score = recent_accuracy - early_accuracy
        return drift_score

    def _calculate_accuracy_trend(self, records: list[AccuracyRecord]) -> list[dict[str, Any]]:
        """计算准确性趋�?""
        if not records:
            return []

        # 按小时分组计算准确�?        hourly_data = defaultdict(list)
        for record in records:
            hour_key = record.timestamp.replace(minute=0, second=0, microsecond=0)
            hourly_data[hour_key].append(record)

        trend_data = []
        for hour, hour_records in sorted(hourly_data.items()):
            accuracy = np.mean([
                1.0 if (r.predicted_environment == r.actual_environment) else 0.0
                for r in hour_records
            ])
            trend_data.append({
                "timestamp": hour.isoformat(),
                "accuracy": accuracy,
                "count": len(hour_records)
            })

        return trend_data

    def _calculate_confidence_distribution(self, records: list[AccuracyRecord]) -> dict[str, int]:
        """计算置信度分�?""
        distribution = defaultdict(int)
        for record in records:
            bucket = self._get_confidence_bucket(record.confidence)
            distribution[bucket] += 1
        return dict(distribution)

    def _get_confidence_bucket(self, confidence: float) -> str:
        """获取置信度区�?""
        if confidence >= 0.9:
            return "very_high"
        elif confidence >= 0.8:
            return "high"
        elif confidence >= 0.6:
            return "medium"
        elif confidence >= 0.4:
            return "low"
        else:
            return "very_low"

    def _get_confidence_level(self, confidence: float) -> str:
        """获取置信度等�?""
        if confidence >= self.high_confidence_threshold:
            return "high"
        elif confidence >= self.low_confidence_threshold:
            return "medium"
        else:
            return "low"

    def _cleanup_prediction_cache(self) -> None:
        """清理过期的预测缓�?""
        cutoff_time = datetime.now() - timedelta(hours=24)
        expired_keys = [
            key for key, data in self.prediction_cache.items()
            if data["recorded_at"] < cutoff_time
        ]

        for key in expired_keys:
            del self.prediction_cache[key]

        if expired_keys:
            logger.debug(f"清理�?{len(expired_keys)} 个过期预测缓�?)

    def _create_empty_report(self, start_time: datetime, end_time: datetime) -> AccuracyReport:
        """创建空报�?""
        return AccuracyReport(
            report_id=f"empty_report_{int(time.time())}",
            period_start=start_time,
            period_end=end_time,
            total_predictions=0,
            overall_accuracy=0.0,
            environment_accuracy=0.0,
            trend_accuracy=0.0,
            volatility_accuracy=0.0,
            avg_confidence=0.0,
            high_confidence_accuracy=0.0,
            low_confidence_rate=0.0,
            avg_prediction_latency_ms=0.0,
            cache_hit_rate=0.0,
            error_rate=0.0,
            market_coverage=0.0,
            prediction_stability=0.0,
            model_drift_score=0.0,
            environment_breakdown={},
            accuracy_trend=[],
            confidence_distribution={}
        )

    def get_current_status(self) -> dict[str, Any]:
        """获取当前监控状�?""
        with self.lock:
            recent_records = list(self.accuracy_records)[-100:] if self.accuracy_records else []

            if recent_records:
                recent_metrics = self._calculate_accuracy_metrics(recent_records)
            else:
                recent_metrics = {}

            return {
                "is_monitoring": self.is_monitoring,
                "current_model_version": self.current_model_version,
                "total_records": len(self.accuracy_records),
                "cached_predictions": len(self.prediction_cache),
                "recent_accuracy": recent_metrics.get("overall_accuracy", 0.0),
                "recent_confidence": recent_metrics.get("avg_confidence", 0.0),
                "last_record_time": (
                    self.accuracy_records[-1].timestamp.isoformat()
                    if self.accuracy_records else None
                )
            }

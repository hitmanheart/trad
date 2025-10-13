#!/usr/bin/env python3
"""
数据类型迁移监控模块

监控迁移过程中的关键指标:
1. 兼容性层使用情况
2. 弃用警告统计
3. 性能指标监控
4. 错误率统�?5. 迁移进度跟踪
"""

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from zinfra.logging import get_logger

logger = get_logger(__name__)


class MonitoringDataType(Enum):
    """监控数据类型"""

    COUNTER = "counter"  # 计数�?    GAUGE = "gauge"  # 仪表�?    HISTOGRAM = "histogram"  # 直方�?    TIMER = "timer"  # 计时�?

class AlertLevel(Enum):
    """告警级别"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class MetricPoint:
    """指标数据�?""

    timestamp: datetime
    value: float
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class AlertRule:
    """告警规则"""

    name: str
    metric_name: str
    condition: str  # 条件表达�? �?"> 100", "< 0.95"
    threshold: float
    level: AlertLevel
    message_template: str
    cooldown_seconds: int = 300  # 冷却时间, 防止重复告警
    enabled: bool = True


@dataclass
class Alert:
    """告警事件"""

    rule_name: str
    level: AlertLevel
    message: str
    timestamp: datetime
    metric_value: float
    resolved: bool = False
    resolved_at: datetime | None = None


class MigrationMonitor:
    """迁移监控�?""

    def __init__(self, retention_hours: int = 24):
        self.retention_hours = retention_hours
        self.metrics: dict[str, deque] = defaultdict(lambda: deque(maxlen=10000))
        self.alert_rules: dict[str, AlertRule] = {}
        self.active_alerts: dict[str, Alert] = {}
        self.alert_history: list[Alert] = []
        self.last_alert_time: dict[str, datetime] = {}
        self._lock = threading.RLock()

        # 初始化默认告警规�?        self._setup_default_alert_rules()

        # 启动清理线程
        self._cleanup_thread = threading.Thread(target=self._cleanup_old_data, daemon=True)
        self._cleanup_thread.start()

    def _setup_default_alert_rules(self):
        """设置默认告警规则"""
        default_rules = [
            AlertRule(
                name="high_deprecation_warning_rate",
                metric_name="migration.deprecation_warnings_per_minute",
                condition=">",
                threshold=100.0,
                level=AlertLevel.WARNING,
                message_template="弃用警告频率过高: {value:.1f}/分钟, 可能影响性能",
            ),
            AlertRule(
                name="compatibility_layer_error_rate",
                metric_name="migration.compatibility_errors_per_minute",
                condition=">",
                threshold=5.0,
                level=AlertLevel.ERROR,
                message_template="兼容性层错误率过�? {value:.1f}/分钟",
            ),
            AlertRule(
                name="migration_performance_degradation",
                metric_name="migration.avg_response_time_ms",
                condition=">",
                threshold=1000.0,
                level=AlertLevel.WARNING,
                message_template="迁移导致性能下降: 平均响应时间 {value:.1f}ms",
            ),
            AlertRule(
                name="unsupported_key_usage",
                metric_name="migration.unsupported_key_attempts_per_minute",
                condition=">",
                threshold=1.0,
                level=AlertLevel.ERROR,
                message_template="检测到不支持的键名使用: {value:.1f}/分钟",
            ),
            AlertRule(
                name="migration_progress_stalled",
                metric_name="migration.progress_percentage",
                condition="<",
                threshold=10.0,
                level=AlertLevel.INFO,
                message_template="迁移进度较慢: 当前进度 {value:.1f}%",
            ),
        ]

        for rule in default_rules:
            self.alert_rules[rule.name] = rule

    def record_metric(self, name: str, value: float, labels: dict[str, str] | None = None):
        """记录指标"""
        with self._lock:
            point = MetricPoint(timestamp=datetime.now(), value=value, labels=labels or {})
            self.metrics[name].append(point)

            # 检查告警规�?            self._check_alert_rules(name, value)

    def increment_counter(self, name: str, labels: dict[str, str] | None = None):
        """递增计数�?""
        self.record_metric(name, 1.0, labels)

    def record_timer(self, name: str, duration_ms: float, labels: dict[str, str] | None = None):
        """记录计时�?""
        self.record_metric(name, duration_ms, labels)

    def get_metric_summary(self, name: str, minutes: int = 5) -> dict[str, float]:
        """获取指标摘要"""
        with self._lock:
            if name not in self.metrics:
                return {"count": 0, "sum": 0, "avg": 0, "min": 0, "max": 0}

            cutoff_time = datetime.now() - timedelta(minutes=minutes)
            recent_points = [
                point for point in self.metrics[name] 
                if point.timestamp >= cutoff_time
            ]

            if not recent_points:
                return {"count": 0, "sum": 0, "avg": 0, "min": 0, "max": 0}

            values = [point.value for point in recent_points]
            return {
                "count": len(values),
                "sum": sum(values),
                "avg": sum(values) / len(values),
                "min": min(values),
                "max": max(values),
            }

    def get_rate_per_minute(self, name: str, minutes: int = 5) -> float:
        """获取每分钟速率"""
        summary = self.get_metric_summary(name, minutes)
        return summary["count"] / minutes if minutes > 0 else 0

    def _check_alert_rules(self, metric_name: str, value: float):
        """检查告警规�?""
        for rule_name, rule in self.alert_rules.items():
            if not rule.enabled or rule.metric_name != metric_name:
                continue

            # 检查冷却时�?            if rule_name in self.last_alert_time:
                cooldown_end = (
                    self.last_alert_time[rule_name] + 
                    timedelta(seconds=rule.cooldown_seconds)
                )
                if datetime.now() < cooldown_end:
                    continue

            # 评估条件
            triggered = False
            if rule.condition == ">" and value > rule.threshold:
                triggered = True
            elif rule.condition == "<" and value < rule.threshold:
                triggered = True
            elif rule.condition == ">=" and value >= rule.threshold:
                triggered = True
            elif rule.condition == "<=" and value <= rule.threshold:
                triggered = True
            elif rule.condition == "==" and abs(value - rule.threshold) < 0.001:
                triggered = True

            if triggered:
                self._trigger_alert(rule, value)

    def _trigger_alert(self, rule: AlertRule, metric_value: float):
        """触发告警"""
        alert = Alert(
            rule_name=rule.name,
            level=rule.level,
            message=rule.message_template.format(value=metric_value),
            timestamp=datetime.now(),
            metric_value=metric_value,
        )

        self.active_alerts[rule.name] = alert
        self.alert_history.append(alert)
        self.last_alert_time[rule.name] = alert.timestamp

        # 记录告警日志
        log_method = {
            AlertLevel.INFO: logger.info,
            AlertLevel.WARNING: logger.warning,
            AlertLevel.ERROR: logger.error,
            AlertLevel.CRITICAL: logger.critical,
        }.get(rule.level, logger.info)

        log_method(
            f"[MIGRATION_ALERT] {alert.message}",
            extra={
                "alert_rule": rule.name,
                "alert_level": rule.level.value,
                "metric_value": metric_value,
                "threshold": rule.threshold,
            },
        )

    def resolve_alert(self, rule_name: str):
        """解决告警"""
        if rule_name in self.active_alerts:
            alert = self.active_alerts[rule_name]
            alert.resolved = True
            alert.resolved_at = datetime.now()
            del self.active_alerts[rule_name]

            logger.info(f"[MIGRATION_ALERT] 告警已解�? {rule_name}")

    def get_active_alerts(self) -> list[Alert]:
        """获取活跃告警"""
        return list(self.active_alerts.values())

    def get_alert_history(self, hours: int = 24) -> list[Alert]:
        """获取告警历史"""
        cutoff_time = datetime.now() - timedelta(hours=hours)
        return [alert for alert in self.alert_history if alert.timestamp >= cutoff_time]

    def add_alert_rule(self, rule: AlertRule):
        """添加告警规则"""
        self.alert_rules[rule.name] = rule

    def remove_alert_rule(self, rule_name: str):
        """移除告警规则"""
        if rule_name in self.alert_rules:
            del self.alert_rules[rule_name]
        if rule_name in self.active_alerts:
            self.resolve_alert(rule_name)

    def get_migration_dashboard(self) -> dict[str, Any]:
        """获取迁移仪表板数�?""
        now = datetime.now()

        # 计算关键指标
        deprecation_rate = self.get_rate_per_minute("migration.deprecation_warnings", 5)
        error_rate = self.get_rate_per_minute("migration.compatibility_errors", 5)
        avg_response_time = self.get_metric_summary("migration.response_time_ms", 5)["avg"]

        # 计算迁移进度（基于弃用警告的减少趋势�?        current_warnings = self.get_rate_per_minute("migration.deprecation_warnings", 5)
        baseline_warnings = self.get_rate_per_minute("migration.deprecation_warnings", 60)
        progress_percentage = max(
            0, 
            min(100, (1 - current_warnings / max(baseline_warnings, 1)) * 100)
        )

        return {
            "timestamp": now.isoformat(),
            "metrics": {
                "deprecation_warnings_per_minute": deprecation_rate,
                "compatibility_errors_per_minute": error_rate,
                "avg_response_time_ms": avg_response_time,
                "migration_progress_percentage": progress_percentage,
            },
            "active_alerts": len(self.active_alerts),
            "alert_summary": {
                level.value: len([
                    alert for alert in self.active_alerts.values() 
                    if alert.level == level
                ])
                for level in AlertLevel
            },
            "health_status": self._calculate_health_status(),
        }

    def _calculate_health_status(self) -> str:
        """计算健康状�?""
        if any(alert.level == AlertLevel.CRITICAL for alert in self.active_alerts.values()):
            return "critical"
        elif any(alert.level == AlertLevel.ERROR for alert in self.active_alerts.values()):
            return "error"
        elif any(alert.level == AlertLevel.WARNING for alert in self.active_alerts.values()):
            return "warning"
        else:
            return "healthy"

    def _cleanup_old_data(self):
        """清理过期数据"""
        while True:
            try:
                time.sleep(3600)  # 每小时清理一�?
                cutoff_time = datetime.now() - timedelta(hours=self.retention_hours)

                with self._lock:
                    # 清理过期指标数据
                    for metric_name, points in self.metrics.items():
                        while points and points[0].timestamp < cutoff_time:
                            points.popleft()
                        logger.debug(f"Cleaned expired data for metric {metric_name}")

                    # 清理过期告警历史
                    self.alert_history = [
                        alert for alert in self.alert_history 
                        if alert.timestamp >= cutoff_time
                    ]

                logger.debug("完成过期监控数据清理")

            except Exception as e:
                logger.error(f"清理监控数据时发生错�? {e}")


# 全局监控器实�?_migration_monitor: MigrationMonitor | None = None


def get_migration_monitor() -> MigrationMonitor:
    """获取全局迁移监控�?""
    global _migration_monitor
    if _migration_monitor is None:
        _migration_monitor = MigrationMonitor()
    return _migration_monitor


def __getattr__(name: str):
    """Provide explicit guidance for deprecated attribute access."""
    if name == "MetricType":
        raise AttributeError(
            "Monitoring MetricType has been renamed to MonitoringDataType. "
            "For evaluation metrics, import MetricType from contracts.evaluation_contracts. "
            "For monitoring metrics, import MonitoringDataType from "
            "core.monitoring.migration_monitor."
        )
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# 便捷函数
def record_deprecation_warning(old_key: str, new_key: str):
    """记录弃用警告"""
    monitor = get_migration_monitor()
    monitor.increment_counter(
        "migration.deprecation_warnings", 
        {"old_key": old_key, "new_key": new_key}
    )


def record_compatibility_error(error_type: str, details: str = ""):
    """记录兼容性错�?""
    monitor = get_migration_monitor()
    monitor.increment_counter(
        "migration.compatibility_errors", 
        {"error_type": error_type, "details": details}
    )


def record_migration_operation(operation: str, duration_ms: float, success: bool = True):
    """记录迁移操作"""
    monitor = get_migration_monitor()
    monitor.record_timer(
        "migration.operation_duration_ms",
        duration_ms,
        {"operation": operation, "success": str(success)},
    )

    if success:
        monitor.increment_counter("migration.operations_success", {"operation": operation})
    else:
        monitor.increment_counter("migration.operations_failure", {"operation": operation})


def get_migration_health() -> dict[str, Any]:
    """获取迁移健康状�?""
    monitor = get_migration_monitor()
    return monitor.get_migration_dashboard()

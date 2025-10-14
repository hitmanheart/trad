"""迁移监控模块

提供迁移过程的监控功能，包括：
1. 指标收集和统计
2. 告警规则管理
3. 错误率统计
4. 迁移进度跟踪
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class MetricData:
    """指标数据"""

    name: str
    value: float
    timestamp: float = field(default_factory=time.time)
    tags: dict[str, str] = field(default_factory=dict)


@dataclass
class AlertRule:
    """告警规则"""

    name: str
    metric_name: str
    condition: str  # 条件表达式，如"> 100", "< 0.95"
    severity: str = "warning"
    message_template: str = "告警: {name} 当前值: {value}"
    cooldown_seconds: int = 300  # 冷却时间


class MigrationMonitor:
    """迁移监控器"""

    def __init__(self):
        self._metrics: dict[str, list[MetricData]] = {}
        self._alert_rules: dict[str, AlertRule] = {}
        self._alerts: dict[str, dict[str, Any]] = {}
        self.last_alert_time: dict[str, float] = {}
        self._lock = threading.RLock()

        # 初始化默认告警规则
        self._setup_default_alert_rules()

        # 启动后台清理线程
        self._cleanup_thread = threading.Thread(target=self._cleanup_old_metrics, daemon=True)
        self._cleanup_thread.start()

    def _setup_default_alert_rules(self):
        """设置默认告警规则"""
        default_rules = [
            AlertRule(
                name="high_error_rate",
                metric_name="migration.errors",
                condition="> 10",
                severity="critical",
                message_template="兼容性层错误率过高: {value:.1f}/分钟",
                cooldown_seconds=600,
            ),
            AlertRule(
                name="slow_migration",
                metric_name="migration.duration",
                condition="> 3600",
                severity="warning",
                message_template="迁移过程过慢: {value:.1f}秒",
                cooldown_seconds=300,
            ),
        ]

        for rule in default_rules:
            self._alert_rules[rule.name] = rule

    def record_metric(self, name: str, value: float, tags: dict[str, str] | None = None):
        """记录指标"""
        with self._lock:
            if name not in self._metrics:
                self._metrics[name] = []

            metric_data = MetricData(name=name, value=value, tags=tags or {})
            self._metrics[name].append(metric_data)

            # 检查告警规则
            self._check_alert_rules(name, value)

    def increment_counter(self, name: str, value: int = 1, tags: dict[str, str] | None = None):
        """递增计数器"""
        self.record_metric(name, value, tags)

    def record_timer(self, name: str, duration: float, tags: dict[str, str] | None = None):
        """记录计时器"""
        self.record_metric(name, duration, tags)

    def _check_alert_rules(self, metric_name: str, value: float):
        """检查告警规则"""
        for rule_name, rule in self._alert_rules.items():
            if rule.metric_name != metric_name:
                continue

            # 检查冷却时间
            if rule_name in self.last_alert_time:
                time_since_last_alert = time.time() - self.last_alert_time[rule_name]
                if time_since_last_alert < rule.cooldown_seconds:
                    continue

            # 检查条件
            if self._evaluate_condition(value, rule.condition):
                self._trigger_alert(rule_name, rule, value)

    def _evaluate_condition(self, value: float, condition: str) -> bool:
        """评估条件"""
        try:
            # 简单的条件评估
            if condition.startswith(">"):
                threshold = float(condition[1:].strip())
                return value > threshold
            elif condition.startswith("<"):
                threshold = float(condition[1:].strip())
                return value < threshold
            elif condition.startswith("=="):
                threshold = float(condition[2:].strip())
                return value == threshold
            else:
                return False
        except (ValueError, TypeError):
            return False

    def _trigger_alert(self, rule_name: str, rule: AlertRule, value: float):
        """触发告警"""
        message = rule.message_template.format(name=rule.name, value=value)

        alert_data = {
            "rule_name": rule_name,
            "metric_name": rule.metric_name,
            "value": value,
            "severity": rule.severity,
            "message": message,
            "timestamp": time.time(),
        }

        with self._lock:
            self._alerts[rule_name] = alert_data
            self.last_alert_time[rule_name] = time.time()

        logger.warning(f"[MIGRATION_ALERT] {message}")

    def get_migration_dashboard_data(self) -> dict[str, Any]:
        """获取迁移仪表板数据"""
        with self._lock:
            # 计算迁移进度（基于弃用警告的减少趋势）
            current_warnings = self.get_rate_per_minute("migration.deprecation_warnings", 5)

            # 计算错误率
            error_rate = self.get_rate_per_minute("migration.errors", 5)

            # 计算健康状态
            health_status = self._calculate_health_status()

            return {
                "migration_progress": max(0, min(100, 100 - current_warnings * 10)),
                "error_rate": error_rate,
                "health_status": health_status,
                "active_alerts": len(self._alerts),
                "total_metrics": len(self._metrics),
            }

    def _calculate_health_status(self) -> str:
        """计算健康状态"""
        error_rate = self.get_rate_per_minute("migration.errors", 5)

        if error_rate > 10:
            return "critical"
        elif error_rate > 5:
            return "warning"
        else:
            return "healthy"

    def get_rate_per_minute(self, metric_name: str, window_minutes: int = 5) -> float:
        """获取每分钟速率"""
        with self._lock:
            if metric_name not in self._metrics:
                return 0.0

            metrics = self._metrics[metric_name]
            cutoff_time = time.time() - (window_minutes * 60)

            recent_metrics = [m for m in metrics if m.timestamp >= cutoff_time]

            if not recent_metrics:
                return 0.0

            total_value = sum(m.value for m in recent_metrics)
            return total_value / window_minutes

    def _cleanup_old_metrics(self):
        """清理旧指标数据"""
        while True:
            try:
                with self._lock:
                    cutoff_time = time.time() - (60 * 60 * 24)  # 保留24小时数据

                    for metric_name in list(self._metrics.keys()):
                        self._metrics[metric_name] = [
                            m for m in self._metrics[metric_name] if m.timestamp >= cutoff_time
                        ]

                        # 如果指标为空，删除键
                        if not self._metrics[metric_name]:
                            del self._metrics[metric_name]

                time.sleep(3600)  # 每小时清理一次
            except Exception as e:
                logger.error(f"清理监控数据时发生错误: {e}")
                time.sleep(60)


# 全局监控器实例
_migration_monitor: MigrationMonitor | None = None


def get_migration_monitor() -> MigrationMonitor:
    """获取全局迁移监控器"""
    global _migration_monitor
    if _migration_monitor is None:
        _migration_monitor = MigrationMonitor()
    return _migration_monitor


def record_migration_error(error_type: str, details: str = ""):
    """记录兼容性错误"""
    monitor = get_migration_monitor()
    monitor.increment_counter("migration.errors", tags={"error_type": error_type})

    if details:
        logger.error(f"迁移错误 [{error_type}]: {details}")


def record_compatibility_error(error_type: str, details: str = ""):
    """记录兼容性错误（别名函数，保持向后兼容）"""
    record_migration_error(error_type, details)


def record_migration_operation(operation: str, details: str = ""):
    """记录迁移操作"""
    monitor = get_migration_monitor()
    monitor.increment_counter("migration.operations", tags={"operation": operation})

    if details:
        logger.info(f"迁移操作 [{operation}]: {details}")


def record_deprecation_warning(old_key: str, new_key: str):
    """记录弃用警告"""
    monitor = get_migration_monitor()
    monitor.increment_counter(
        "migration.deprecation_warnings", tags={"old_key": old_key, "new_key": new_key}
    )

    logger.warning(f"使用已弃用的键名 '{old_key}'，请改用 '{new_key}'")


def get_migration_health_status() -> dict[str, Any]:
    """获取迁移健康状态"""
    monitor = get_migration_monitor()
    return monitor.get_migration_dashboard_data()

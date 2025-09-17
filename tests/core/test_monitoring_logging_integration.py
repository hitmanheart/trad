#!/usr/bin/env python3
"""
监控和日志系统集成测试

测试监控和日志系统的完整功能，包括：
- 系统性能监控和指标收集
- 应用日志记录和管理
- 错误追踪和告警机制
- 分布式追踪和链路监控
- 日志聚合和分析
- 监控数据可视化
- 告警规则和通知
- 日志轮转和归档
"""

import gzip
import json
import logging
import os
import random
import shutil
import statistics
import tempfile
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from threading import Event, Lock, RLock
from typing import Any

import psutil
import pytest


class LogLevel(Enum):
    """日志级别"""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class MetricType(Enum):
    """指标类型"""

    COUNTER = "counter"  # 计数器
    GAUGE = "gauge"  # 仪表盘
    HISTOGRAM = "histogram"  # 直方图
    SUMMARY = "summary"  # 摘要
    TIMER = "timer"  # 计时器


class AlertSeverity(Enum):
    """告警严重程度"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(Enum):
    """告警状态"""

    ACTIVE = "active"
    RESOLVED = "resolved"
    SUPPRESSED = "suppressed"
    ACKNOWLEDGED = "acknowledged"


class TraceStatus(Enum):
    """追踪状态"""

    STARTED = "started"
    FINISHED = "finished"
    ERROR = "error"
    TIMEOUT = "timeout"


@dataclass
class LogEntry:
    """日志条目"""

    timestamp: datetime
    level: LogLevel
    logger_name: str
    message: str
    module: str
    function: str
    line_number: int
    thread_id: int
    process_id: int
    trace_id: str | None = None
    span_id: str | None = None
    user_id: str | None = None
    session_id: str | None = None
    request_id: str | None = None
    extra_data: dict[str, Any] = field(default_factory=dict)
    exception_info: str | None = None
    stack_trace: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "timestamp": self.timestamp.isoformat(),
            "level": self.level.value,
            "logger_name": self.logger_name,
            "message": self.message,
            "module": self.module,
            "function": self.function,
            "line_number": self.line_number,
            "thread_id": self.thread_id,
            "process_id": self.process_id,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "request_id": self.request_id,
            "extra_data": self.extra_data,
            "exception_info": self.exception_info,
            "stack_trace": self.stack_trace,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LogEntry":
        """从字典创建"""
        return cls(
            timestamp=datetime.fromisoformat(data["timestamp"]),
            level=LogLevel(data["level"]),
            logger_name=data["logger_name"],
            message=data["message"],
            module=data["module"],
            function=data["function"],
            line_number=data["line_number"],
            thread_id=data["thread_id"],
            process_id=data["process_id"],
            trace_id=data.get("trace_id"),
            span_id=data.get("span_id"),
            user_id=data.get("user_id"),
            session_id=data.get("session_id"),
            request_id=data.get("request_id"),
            extra_data=data.get("extra_data", {}),
            exception_info=data.get("exception_info"),
            stack_trace=data.get("stack_trace"),
        )


@dataclass
class MetricPoint:
    """指标数据点"""

    name: str
    value: int | float
    timestamp: datetime
    metric_type: MetricType
    tags: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    unit: str | None = None
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "name": self.name,
            "value": self.value,
            "timestamp": self.timestamp.isoformat(),
            "metric_type": self.metric_type.value,
            "tags": self.tags,
            "labels": self.labels,
            "unit": self.unit,
            "description": self.description,
        }


@dataclass
class Alert:
    """告警"""

    id: str
    name: str
    description: str
    severity: AlertSeverity
    status: AlertStatus
    created_at: datetime
    updated_at: datetime
    rule_id: str
    metric_name: str
    threshold_value: int | float
    current_value: int | float
    tags: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    resolved_at: datetime | None = None
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None
    suppressed_until: datetime | None = None
    notification_sent: bool = False

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "severity": self.severity.value,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "rule_id": self.rule_id,
            "metric_name": self.metric_name,
            "threshold_value": self.threshold_value,
            "current_value": self.current_value,
            "tags": self.tags,
            "labels": self.labels,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "acknowledged_at": self.acknowledged_at.isoformat() if self.acknowledged_at else None,
            "acknowledged_by": self.acknowledged_by,
            "suppressed_until": self.suppressed_until.isoformat()
            if self.suppressed_until
            else None,
            "notification_sent": self.notification_sent,
        }


@dataclass
class TraceSpan:
    """追踪跨度"""

    trace_id: str
    span_id: str
    parent_span_id: str | None
    operation_name: str
    service_name: str
    start_time: datetime
    end_time: datetime | None
    duration: float | None  # 毫秒
    status: TraceStatus
    tags: dict[str, str] = field(default_factory=dict)
    logs: list[dict[str, Any]] = field(default_factory=list)
    baggage: dict[str, str] = field(default_factory=dict)
    error: str | None = None

    def finish(self, error: str | None = None) -> None:
        """结束跨度"""
        self.end_time = datetime.now()
        if self.start_time:
            self.duration = (self.end_time - self.start_time).total_seconds() * 1000

        if error:
            self.error = error
            self.status = TraceStatus.ERROR
        else:
            self.status = TraceStatus.FINISHED

    def add_log(self, level: str, message: str, **kwargs) -> None:
        """添加日志"""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "level": level,
            "message": message,
            **kwargs,
        }
        self.logs.append(log_entry)

    def set_tag(self, key: str, value: str) -> None:
        """设置标签"""
        self.tags[key] = value

    def set_baggage(self, key: str, value: str) -> None:
        """设置行李"""
        self.baggage[key] = value

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "operation_name": self.operation_name,
            "service_name": self.service_name,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration": self.duration,
            "status": self.status.value,
            "tags": self.tags,
            "logs": self.logs,
            "baggage": self.baggage,
            "error": self.error,
        }


class MockLogHandler(logging.Handler):
    """模拟日志处理器"""

    def __init__(self, level=logging.NOTSET):
        super().__init__(level)
        self.log_entries: list[LogEntry] = []
        self._lock = Lock()

    def emit(self, record: logging.LogRecord) -> None:
        """发出日志记录"""
        with self._lock:
            # 提取追踪信息
            trace_id = getattr(record, "trace_id", None)
            span_id = getattr(record, "span_id", None)
            user_id = getattr(record, "user_id", None)
            session_id = getattr(record, "session_id", None)
            request_id = getattr(record, "request_id", None)

            # 提取额外数据
            extra_data = {}
            for key, value in record.__dict__.items():
                if key not in [
                    "name",
                    "msg",
                    "args",
                    "levelname",
                    "levelno",
                    "pathname",
                    "filename",
                    "module",
                    "lineno",
                    "funcName",
                    "created",
                    "msecs",
                    "relativeCreated",
                    "thread",
                    "threadName",
                    "processName",
                    "process",
                    "getMessage",
                    "exc_info",
                    "exc_text",
                    "stack_info",
                    "trace_id",
                    "span_id",
                    "user_id",
                    "session_id",
                    "request_id",
                ]:
                    extra_data[key] = value

            # 处理异常信息
            exception_info = None
            stack_trace = None
            if record.exc_info:
                exception_info = str(record.exc_info[1]) if record.exc_info[1] else None
                stack_trace = self.format(record) if record.exc_info else None

            log_entry = LogEntry(
                timestamp=datetime.fromtimestamp(record.created),
                level=LogLevel(record.levelname),
                logger_name=record.name,
                message=record.getMessage(),
                module=record.module,
                function=record.funcName,
                line_number=record.lineno,
                thread_id=record.thread,
                process_id=record.process,
                trace_id=trace_id,
                span_id=span_id,
                user_id=user_id,
                session_id=session_id,
                request_id=request_id,
                extra_data=extra_data,
                exception_info=exception_info,
                stack_trace=stack_trace,
            )

            self.log_entries.append(log_entry)

    def get_logs(
        self,
        level: LogLevel | None = None,
        logger_name: str | None = None,
        trace_id: str | None = None,
    ) -> list[LogEntry]:
        """获取日志条目"""
        with self._lock:
            filtered_logs = self.log_entries

            if level:
                filtered_logs = [log for log in filtered_logs if log.level == level]

            if logger_name:
                filtered_logs = [log for log in filtered_logs if log.logger_name == logger_name]

            if trace_id:
                filtered_logs = [log for log in filtered_logs if log.trace_id == trace_id]

            return filtered_logs

    def clear(self) -> None:
        """清空日志"""
        with self._lock:
            self.log_entries.clear()


class MockMetricsCollector:
    """模拟指标收集器"""

    def __init__(self):
        self.metrics: list[MetricPoint] = []
        self.counters: dict[str, float] = defaultdict(float)
        self.gauges: dict[str, float] = {}
        self.histograms: dict[str, list[float]] = defaultdict(list)
        self.timers: dict[str, list[float]] = defaultdict(list)
        self._lock = RLock()

    def counter(self, name: str, value: float = 1.0, tags: dict[str, str] | None = None) -> None:
        """计数器指标"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            self.counters[key] += value

            metric = MetricPoint(
                name=name,
                value=value,
                timestamp=datetime.now(),
                metric_type=MetricType.COUNTER,
                tags=tags or {},
            )
            self.metrics.append(metric)

    def gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """仪表盘指标"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            self.gauges[key] = value

            metric = MetricPoint(
                name=name,
                value=value,
                timestamp=datetime.now(),
                metric_type=MetricType.GAUGE,
                tags=tags or {},
            )
            self.metrics.append(metric)

    def histogram(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """直方图指标"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            self.histograms[key].append(value)

            metric = MetricPoint(
                name=name,
                value=value,
                timestamp=datetime.now(),
                metric_type=MetricType.HISTOGRAM,
                tags=tags or {},
            )
            self.metrics.append(metric)

    def timer(self, name: str, tags: dict[str, str] | None = None):
        """计时器上下文管理器"""
        return TimerContext(self, name, tags or {})

    def record_timer(self, name: str, duration: float, tags: dict[str, str] | None = None) -> None:
        """记录计时器指标"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            self.timers[key].append(duration)

            metric = MetricPoint(
                name=name,
                value=duration,
                timestamp=datetime.now(),
                metric_type=MetricType.TIMER,
                tags=tags or {},
                unit="ms",
            )
            self.metrics.append(metric)

    def _get_metric_key(self, name: str, tags: dict[str, str]) -> str:
        """获取指标键"""
        if not tags:
            return name

        sorted_tags = sorted(tags.items())
        tag_string = ",".join(f"{k}={v}" for k, v in sorted_tags)
        return f"{name}[{tag_string}]"

    def get_counter_value(self, name: str, tags: dict[str, str] | None = None) -> float:
        """获取计数器值"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            return self.counters.get(key, 0.0)

    def get_gauge_value(self, name: str, tags: dict[str, str] | None = None) -> float | None:
        """获取仪表盘值"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            return self.gauges.get(key)

    def get_histogram_stats(
        self, name: str, tags: dict[str, str] | None = None
    ) -> dict[str, float]:
        """获取直方图统计"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            values = self.histograms.get(key, [])

            if not values:
                return {}

            return {
                "count": len(values),
                "sum": sum(values),
                "min": min(values),
                "max": max(values),
                "mean": statistics.mean(values),
                "median": statistics.median(values),
                "p95": self._percentile(values, 0.95),
                "p99": self._percentile(values, 0.99),
            }

    def get_timer_stats(self, name: str, tags: dict[str, str] | None = None) -> dict[str, float]:
        """获取计时器统计"""
        with self._lock:
            key = self._get_metric_key(name, tags or {})
            values = self.timers.get(key, [])

            if not values:
                return {}

            return {
                "count": len(values),
                "sum": sum(values),
                "min": min(values),
                "max": max(values),
                "mean": statistics.mean(values),
                "median": statistics.median(values),
                "p95": self._percentile(values, 0.95),
                "p99": self._percentile(values, 0.99),
            }

    def _percentile(self, values: list[float], percentile: float) -> float:
        """计算百分位数"""
        if not values:
            return 0.0

        sorted_values = sorted(values)
        index = int(len(sorted_values) * percentile)
        return sorted_values[min(index, len(sorted_values) - 1)]

    def get_all_metrics(self, since: datetime | None = None) -> list[MetricPoint]:
        """获取所有指标"""
        with self._lock:
            if since:
                return [m for m in self.metrics if m.timestamp >= since]
            return self.metrics.copy()

    def clear(self) -> None:
        """清空指标"""
        with self._lock:
            self.metrics.clear()
            self.counters.clear()
            self.gauges.clear()
            self.histograms.clear()
            self.timers.clear()


class TimerContext:
    """计时器上下文管理器"""

    def __init__(self, collector: MockMetricsCollector, name: str, tags: dict[str, str]):
        self.collector = collector
        self.name = name
        self.tags = tags
        self.start_time = None

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.start_time:
            duration = (time.time() - self.start_time) * 1000  # 转换为毫秒
            self.collector.record_timer(self.name, duration, self.tags)


class MockAlertManager:
    """模拟告警管理器"""

    def __init__(self):
        self.alerts: dict[str, Alert] = {}
        self.alert_rules: dict[str, dict[str, Any]] = {}
        self.notification_handlers: list[Callable[[Alert], None]] = []
        self._lock = RLock()

    def add_alert_rule(
        self,
        rule_id: str,
        metric_name: str,
        condition: str,
        threshold: int | float,
        severity: AlertSeverity,
        description: str = "",
    ) -> None:
        """添加告警规则"""
        with self._lock:
            self.alert_rules[rule_id] = {
                "metric_name": metric_name,
                "condition": condition,  # 'gt', 'lt', 'eq', 'gte', 'lte'
                "threshold": threshold,
                "severity": severity,
                "description": description,
            }

    def check_alerts(self, metrics: list[MetricPoint]) -> list[Alert]:
        """检查告警"""
        with self._lock:
            new_alerts = []

            for metric in metrics:
                for rule_id, rule in self.alert_rules.items():
                    if metric.name == rule["metric_name"]:
                        should_alert = self._evaluate_condition(
                            metric.value, rule["condition"], rule["threshold"]
                        )

                        alert_key = f"{rule_id}_{metric.name}_{hash(str(metric.tags))}"

                        if should_alert:
                            if (
                                alert_key not in self.alerts
                                or self.alerts[alert_key].status == AlertStatus.RESOLVED
                            ):
                                # 创建新告警
                                alert = Alert(
                                    id=alert_key,
                                    name=f"Alert for {metric.name}",
                                    description=rule["description"]
                                    or f"{metric.name} {rule['condition']} {rule['threshold']}",
                                    severity=rule["severity"],
                                    status=AlertStatus.ACTIVE,
                                    created_at=datetime.now(),
                                    updated_at=datetime.now(),
                                    rule_id=rule_id,
                                    metric_name=metric.name,
                                    threshold_value=rule["threshold"],
                                    current_value=metric.value,
                                    tags=metric.tags,
                                )

                                self.alerts[alert_key] = alert
                                new_alerts.append(alert)

                                # 发送通知
                                self._send_notification(alert)
                        else:
                            # 解决告警
                            if (
                                alert_key in self.alerts
                                and self.alerts[alert_key].status == AlertStatus.ACTIVE
                            ):
                                self.alerts[alert_key].status = AlertStatus.RESOLVED
                                self.alerts[alert_key].resolved_at = datetime.now()
                                self.alerts[alert_key].updated_at = datetime.now()

            return new_alerts

    def _evaluate_condition(
        self, value: int | float, condition: str, threshold: int | float
    ) -> bool:
        """评估告警条件"""
        if condition == "gt":
            return value > threshold
        elif condition == "lt":
            return value < threshold
        elif condition == "eq":
            return value == threshold
        elif condition == "gte":
            return value >= threshold
        elif condition == "lte":
            return value <= threshold
        else:
            return False

    def _send_notification(self, alert: Alert) -> None:
        """发送通知"""
        for handler in self.notification_handlers:
            try:
                handler(alert)
                alert.notification_sent = True
            except Exception:
                # 记录通知发送失败
                pass

    def add_notification_handler(self, handler: Callable[[Alert], None]) -> None:
        """添加通知处理器"""
        self.notification_handlers.append(handler)

    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> bool:
        """确认告警"""
        with self._lock:
            if alert_id in self.alerts:
                alert = self.alerts[alert_id]
                alert.status = AlertStatus.ACKNOWLEDGED
                alert.acknowledged_at = datetime.now()
                alert.acknowledged_by = acknowledged_by
                alert.updated_at = datetime.now()
                return True
            return False

    def suppress_alert(self, alert_id: str, duration_minutes: int) -> bool:
        """抑制告警"""
        with self._lock:
            if alert_id in self.alerts:
                alert = self.alerts[alert_id]
                alert.status = AlertStatus.SUPPRESSED
                alert.suppressed_until = datetime.now() + timedelta(minutes=duration_minutes)
                alert.updated_at = datetime.now()
                return True
            return False

    def get_active_alerts(self, severity: AlertSeverity | None = None) -> list[Alert]:
        """获取活跃告警"""
        with self._lock:
            alerts = [alert for alert in self.alerts.values() if alert.status == AlertStatus.ACTIVE]

            if severity:
                alerts = [alert for alert in alerts if alert.severity == severity]

            return alerts

    def get_alert_stats(self) -> dict[str, Any]:
        """获取告警统计"""
        with self._lock:
            total_alerts = len(self.alerts)
            active_alerts = len([a for a in self.alerts.values() if a.status == AlertStatus.ACTIVE])
            resolved_alerts = len(
                [a for a in self.alerts.values() if a.status == AlertStatus.RESOLVED]
            )

            severity_counts = defaultdict(int)
            for alert in self.alerts.values():
                if alert.status == AlertStatus.ACTIVE:
                    severity_counts[alert.severity.value] += 1

            return {
                "total_alerts": total_alerts,
                "active_alerts": active_alerts,
                "resolved_alerts": resolved_alerts,
                "acknowledged_alerts": len(
                    [a for a in self.alerts.values() if a.status == AlertStatus.ACKNOWLEDGED]
                ),
                "suppressed_alerts": len(
                    [a for a in self.alerts.values() if a.status == AlertStatus.SUPPRESSED]
                ),
                "severity_counts": dict(severity_counts),
                "rules_count": len(self.alert_rules),
            }


class MockTracer:
    """模拟分布式追踪器"""

    def __init__(self):
        self.spans: dict[str, TraceSpan] = {}
        self.active_spans: dict[int, TraceSpan] = {}  # thread_id -> span
        self._lock = RLock()

    def start_span(
        self,
        operation_name: str,
        service_name: str = "unknown",
        parent_span: TraceSpan | None = None,
    ) -> TraceSpan:
        """开始新的跨度"""
        with self._lock:
            thread_id = threading.get_ident()

            # 生成ID
            if parent_span:
                trace_id = parent_span.trace_id
                parent_span_id = parent_span.span_id
            else:
                # 检查当前线程是否有活跃的跨度
                current_span = self.active_spans.get(thread_id)
                if current_span:
                    trace_id = current_span.trace_id
                    parent_span_id = current_span.span_id
                else:
                    trace_id = str(uuid.uuid4())
                    parent_span_id = None

            span_id = str(uuid.uuid4())

            span = TraceSpan(
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=parent_span_id,
                operation_name=operation_name,
                service_name=service_name,
                start_time=datetime.now(),
                end_time=None,
                duration=None,
                status=TraceStatus.STARTED,
            )

            self.spans[span_id] = span
            self.active_spans[thread_id] = span

            return span

    def finish_span(self, span: TraceSpan, error: str | None = None) -> None:
        """结束跨度"""
        with self._lock:
            span.finish(error)

            # 从活跃跨度中移除
            thread_id = threading.get_ident()
            if (
                thread_id in self.active_spans
                and self.active_spans[thread_id].span_id == span.span_id
            ):
                del self.active_spans[thread_id]

                # 恢复父跨度为活跃跨度
                if span.parent_span_id:
                    parent_span = self.spans.get(span.parent_span_id)
                    if parent_span and parent_span.status == TraceStatus.STARTED:
                        self.active_spans[thread_id] = parent_span

    def get_active_span(self) -> TraceSpan | None:
        """获取当前活跃跨度"""
        thread_id = threading.get_ident()
        return self.active_spans.get(thread_id)

    def get_trace_spans(self, trace_id: str) -> list[TraceSpan]:
        """获取追踪的所有跨度"""
        with self._lock:
            return [span for span in self.spans.values() if span.trace_id == trace_id]

    def get_span_by_id(self, span_id: str) -> TraceSpan | None:
        """根据ID获取跨度"""
        return self.spans.get(span_id)

    def get_trace_stats(self) -> dict[str, Any]:
        """获取追踪统计"""
        with self._lock:
            total_spans = len(self.spans)
            active_spans = len(self.active_spans)

            # 按服务统计
            service_counts = defaultdict(int)
            operation_counts = defaultdict(int)
            status_counts = defaultdict(int)

            total_duration = 0
            finished_spans = 0

            for span in self.spans.values():
                service_counts[span.service_name] += 1
                operation_counts[span.operation_name] += 1
                status_counts[span.status.value] += 1

                if span.duration is not None:
                    total_duration += span.duration
                    finished_spans += 1

            avg_duration = total_duration / finished_spans if finished_spans > 0 else 0

            return {
                "total_spans": total_spans,
                "active_spans": active_spans,
                "finished_spans": finished_spans,
                "avg_duration_ms": avg_duration,
                "service_counts": dict(service_counts),
                "operation_counts": dict(operation_counts),
                "status_counts": dict(status_counts),
            }

    @contextmanager
    def span(self, operation_name: str, service_name: str = "unknown"):
        """跨度上下文管理器"""
        span = self.start_span(operation_name, service_name)
        try:
            yield span
        except Exception as e:
            self.finish_span(span, str(e))
            raise
        else:
            self.finish_span(span)


class MockSystemMonitor:
    """模拟系统监控器"""

    def __init__(self, metrics_collector: MockMetricsCollector):
        self.metrics_collector = metrics_collector
        self.monitoring = False
        self.monitor_thread = None
        self.monitor_interval = 1.0  # 秒
        self._stop_event = Event()

    def start_monitoring(self) -> None:
        """开始监控"""
        if not self.monitoring:
            self.monitoring = True
            self._stop_event.clear()
            self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
            self.monitor_thread.start()

    def stop_monitoring(self) -> None:
        """停止监控"""
        if self.monitoring:
            self.monitoring = False
            self._stop_event.set()
            if self.monitor_thread:
                self.monitor_thread.join(timeout=5.0)

    def _monitor_loop(self) -> None:
        """监控循环"""
        while not self._stop_event.wait(self.monitor_interval):
            try:
                self._collect_system_metrics()
            except Exception:
                # 记录监控错误
                pass

    def _collect_system_metrics(self) -> None:
        """收集系统指标"""
        try:
            # CPU使用率
            cpu_percent = psutil.cpu_percent(interval=None)
            self.metrics_collector.gauge("system.cpu.usage_percent", cpu_percent, {"type": "total"})

            # 每个CPU核心的使用率
            cpu_percents = psutil.cpu_percent(interval=None, percpu=True)
            for i, cpu_percent in enumerate(cpu_percents):
                self.metrics_collector.gauge(
                    "system.cpu.usage_percent", cpu_percent, {"type": "core", "core": str(i)}
                )

            # 内存使用情况
            memory = psutil.virtual_memory()
            self.metrics_collector.gauge(
                "system.memory.total_bytes", memory.total, {"type": "total"}
            )
            self.metrics_collector.gauge(
                "system.memory.available_bytes", memory.available, {"type": "available"}
            )
            self.metrics_collector.gauge("system.memory.used_bytes", memory.used, {"type": "used"})
            self.metrics_collector.gauge(
                "system.memory.usage_percent", memory.percent, {"type": "usage"}
            )

            # 磁盘使用情况
            disk_usage = psutil.disk_usage("/")
            self.metrics_collector.gauge(
                "system.disk.total_bytes", disk_usage.total, {"mount": "/"}
            )
            self.metrics_collector.gauge("system.disk.used_bytes", disk_usage.used, {"mount": "/"})
            self.metrics_collector.gauge("system.disk.free_bytes", disk_usage.free, {"mount": "/"})
            self.metrics_collector.gauge(
                "system.disk.usage_percent",
                (disk_usage.used / disk_usage.total) * 100,
                {"mount": "/"},
            )

            # 网络IO
            net_io = psutil.net_io_counters()
            self.metrics_collector.counter(
                "system.network.bytes_sent", net_io.bytes_sent, {"direction": "sent"}
            )
            self.metrics_collector.counter(
                "system.network.bytes_recv", net_io.bytes_recv, {"direction": "received"}
            )
            self.metrics_collector.counter(
                "system.network.packets_sent", net_io.packets_sent, {"direction": "sent"}
            )
            self.metrics_collector.counter(
                "system.network.packets_recv", net_io.packets_recv, {"direction": "received"}
            )

            # 进程信息
            process = psutil.Process()
            self.metrics_collector.gauge(
                "process.cpu.usage_percent", process.cpu_percent(), {"pid": str(process.pid)}
            )

            memory_info = process.memory_info()
            self.metrics_collector.gauge(
                "process.memory.rss_bytes", memory_info.rss, {"pid": str(process.pid)}
            )
            self.metrics_collector.gauge(
                "process.memory.vms_bytes", memory_info.vms, {"pid": str(process.pid)}
            )

            # 文件描述符
            try:
                num_fds = process.num_fds()
                self.metrics_collector.gauge(
                    "process.file_descriptors", num_fds, {"pid": str(process.pid)}
                )
            except (AttributeError, psutil.AccessDenied):
                # Windows或权限不足
                pass

            # 线程数
            num_threads = process.num_threads()
            self.metrics_collector.gauge("process.threads", num_threads, {"pid": str(process.pid)})

        except Exception:
            # 记录收集错误
            pass


class MockLogRotator:
    """模拟日志轮转器"""

    def __init__(
        self,
        log_dir: str,
        max_file_size: int = 10 * 1024 * 1024,  # 10MB
        max_files: int = 5,
        compress: bool = True,
    ):
        self.log_dir = Path(log_dir)
        self.max_file_size = max_file_size
        self.max_files = max_files
        self.compress = compress
        self.current_file = None
        self.current_size = 0
        self._lock = Lock()

        # 确保日志目录存在
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def write_log(self, log_entry: LogEntry) -> None:
        """写入日志"""
        with self._lock:
            log_data = json.dumps(log_entry.to_dict()) + "\n"
            log_bytes = log_data.encode("utf-8")

            # 检查是否需要轮转
            if self.current_file is None or self.current_size + len(log_bytes) > self.max_file_size:
                self._rotate_log()

            # 写入当前文件
            with open(self.current_file, "ab") as f:
                f.write(log_bytes)
                self.current_size += len(log_bytes)

    def _rotate_log(self) -> None:
        """轮转日志文件"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        new_file = self.log_dir / f"app_{timestamp}.log"

        # 如果当前文件存在且需要压缩
        if self.current_file and self.current_file.exists() and self.compress:
            compressed_file = self.current_file.with_suffix(".log.gz")
            with open(self.current_file, "rb") as f_in:
                with gzip.open(compressed_file, "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out)
            self.current_file.unlink()  # 删除原文件

        self.current_file = new_file
        self.current_size = 0

        # 清理旧文件
        self._cleanup_old_files()

    def _cleanup_old_files(self) -> None:
        """清理旧的日志文件"""
        log_files = list(self.log_dir.glob("app_*.log*"))
        log_files.sort(key=lambda f: f.stat().st_mtime, reverse=True)

        # 保留最新的文件，删除超出限制的文件
        for old_file in log_files[self.max_files :]:
            try:
                old_file.unlink()
            except Exception:
                pass

    def get_log_files(self) -> list[Path]:
        """获取所有日志文件"""
        return list(self.log_dir.glob("app_*.log*"))

    def read_logs(self, file_path: Path, limit: int | None = None) -> list[LogEntry]:
        """读取日志文件"""
        logs = []

        try:
            if file_path.suffix == ".gz":
                with gzip.open(file_path, "rt", encoding="utf-8") as f:
                    lines = f.readlines()
            else:
                with open(file_path, encoding="utf-8") as f:
                    lines = f.readlines()

            for line in lines:
                if line.strip():
                    try:
                        log_data = json.loads(line.strip())
                        log_entry = LogEntry.from_dict(log_data)
                        logs.append(log_entry)

                        if limit and len(logs) >= limit:
                            break
                    except json.JSONDecodeError:
                        continue

        except Exception:
            pass

        return logs


class TestMonitoringLoggingBasic:
    """监控和日志系统基础功能测试"""

    @pytest.fixture
    def log_handler(self):
        handler = MockLogHandler()
        return handler

    @pytest.fixture
    def metrics_collector(self):
        collector = MockMetricsCollector()
        return collector

    @pytest.fixture
    def alert_manager(self):
        manager = MockAlertManager()
        return manager

    @pytest.fixture
    def tracer(self):
        tracer = MockTracer()
        return tracer

    def test_log_collection_and_filtering(self, log_handler):
        """测试日志收集和过滤"""
        # 设置日志记录器
        logger = logging.getLogger("test_logger")
        logger.setLevel(logging.DEBUG)
        logger.addHandler(log_handler)

        # 记录不同级别的日志
        logger.debug("Debug message")
        logger.info("Info message")
        logger.warning("Warning message")
        logger.error("Error message")
        logger.critical("Critical message")

        # 记录带有追踪信息的日志
        trace_id = str(uuid.uuid4())
        span_id = str(uuid.uuid4())

        logger.info(
            "Traced message",
            extra={
                "trace_id": trace_id,
                "span_id": span_id,
                "user_id": "user123",
                "request_id": "req456",
            },
        )

        # 记录异常日志
        try:
            raise ValueError("Test exception")
        except ValueError:
            logger.exception("Exception occurred")

        # 验证日志收集
        all_logs = log_handler.get_logs()
        assert len(all_logs) == 7  # 6条普通日志 + 1条异常日志

        # 验证日志级别过滤
        error_logs = log_handler.get_logs(level=LogLevel.ERROR)
        assert len(error_logs) == 2  # error + exception

        info_logs = log_handler.get_logs(level=LogLevel.INFO)
        assert len(info_logs) == 2  # info + traced message

        # 验证追踪信息过滤
        traced_logs = log_handler.get_logs(trace_id=trace_id)
        assert len(traced_logs) == 1
        assert traced_logs[0].trace_id == trace_id
        assert traced_logs[0].span_id == span_id
        assert traced_logs[0].user_id == "user123"
        assert traced_logs[0].request_id == "req456"

        # 验证异常信息
        exception_logs = [log for log in all_logs if log.exception_info]
        assert len(exception_logs) == 1
        assert "Test exception" in exception_logs[0].exception_info
        assert exception_logs[0].stack_trace is not None

    def test_metrics_collection_and_aggregation(self, metrics_collector):
        """测试指标收集和聚合"""
        # 测试计数器
        metrics_collector.counter("requests_total", 1.0, {"method": "GET", "status": "200"})
        metrics_collector.counter("requests_total", 1.0, {"method": "GET", "status": "200"})
        metrics_collector.counter("requests_total", 1.0, {"method": "POST", "status": "201"})

        assert (
            metrics_collector.get_counter_value(
                "requests_total", {"method": "GET", "status": "200"}
            )
            == 2.0
        )
        assert (
            metrics_collector.get_counter_value(
                "requests_total", {"method": "POST", "status": "201"}
            )
            == 1.0
        )

        # 测试仪表盘
        metrics_collector.gauge("cpu_usage_percent", 45.5, {"core": "0"})
        metrics_collector.gauge("cpu_usage_percent", 52.3, {"core": "1"})
        metrics_collector.gauge("memory_usage_percent", 78.9)

        assert metrics_collector.get_gauge_value("cpu_usage_percent", {"core": "0"}) == 45.5
        assert metrics_collector.get_gauge_value("cpu_usage_percent", {"core": "1"}) == 52.3
        assert metrics_collector.get_gauge_value("memory_usage_percent") == 78.9

        # 测试直方图
        response_times = [10, 25, 50, 75, 100, 150, 200, 300, 500, 1000]
        for rt in response_times:
            metrics_collector.histogram("response_time_ms", rt, {"endpoint": "/api/users"})

        histogram_stats = metrics_collector.get_histogram_stats(
            "response_time_ms", {"endpoint": "/api/users"}
        )
        assert histogram_stats["count"] == 10
        assert histogram_stats["min"] == 10
        assert histogram_stats["max"] == 1000
        assert histogram_stats["mean"] == 241.0
        assert histogram_stats["p95"] > histogram_stats["median"]

        # 测试计时器
        with metrics_collector.timer("database_query", {"table": "users"}):
            time.sleep(0.01)  # 模拟数据库查询

        with metrics_collector.timer("database_query", {"table": "orders"}):
            time.sleep(0.02)  # 模拟数据库查询

        timer_stats = metrics_collector.get_timer_stats("database_query", {"table": "users"})
        assert timer_stats["count"] == 1
        assert timer_stats["min"] >= 10  # 至少10ms

        # 验证指标数据
        all_metrics = metrics_collector.get_all_metrics()
        assert len(all_metrics) > 0

        # 验证指标类型
        counter_metrics = [m for m in all_metrics if m.metric_type == MetricType.COUNTER]
        gauge_metrics = [m for m in all_metrics if m.metric_type == MetricType.GAUGE]
        histogram_metrics = [m for m in all_metrics if m.metric_type == MetricType.HISTOGRAM]
        timer_metrics = [m for m in all_metrics if m.metric_type == MetricType.TIMER]

        assert len(counter_metrics) == 3
        assert len(gauge_metrics) == 3
        assert len(histogram_metrics) == 10
        assert len(timer_metrics) == 2

    def test_alert_management(self, alert_manager, metrics_collector):
        """测试告警管理"""
        # 添加告警规则
        alert_manager.add_alert_rule(
            "high_cpu_usage",
            "cpu_usage_percent",
            "gt",
            80.0,
            AlertSeverity.HIGH,
            "CPU usage is too high",
        )

        alert_manager.add_alert_rule(
            "low_memory",
            "memory_available_mb",
            "lt",
            100.0,
            AlertSeverity.CRITICAL,
            "Available memory is too low",
        )

        alert_manager.add_alert_rule(
            "high_error_rate",
            "error_rate_percent",
            "gte",
            5.0,
            AlertSeverity.MEDIUM,
            "Error rate is above threshold",
        )

        # 添加通知处理器
        notifications = []

        def notification_handler(alert: Alert):
            notifications.append(alert)

        alert_manager.add_notification_handler(notification_handler)

        # 生成触发告警的指标
        metrics = [
            MetricPoint(
                "cpu_usage_percent", 85.0, datetime.now(), MetricType.GAUGE, {"core": "total"}
            ),
            MetricPoint("memory_available_mb", 50.0, datetime.now(), MetricType.GAUGE),
            MetricPoint(
                "error_rate_percent", 7.5, datetime.now(), MetricType.GAUGE, {"service": "api"}
            ),
            MetricPoint(
                "response_time_ms",
                200.0,
                datetime.now(),
                MetricType.HISTOGRAM,
                {"endpoint": "/api/users"},
            ),
        ]

        # 检查告警
        new_alerts = alert_manager.check_alerts(metrics)

        # 验证告警生成
        assert len(new_alerts) == 3  # CPU、内存、错误率告警
        assert len(notifications) == 3  # 应该发送3个通知

        # 验证告警内容
        cpu_alert = next((a for a in new_alerts if a.metric_name == "cpu_usage_percent"), None)
        assert cpu_alert is not None
        assert cpu_alert.severity == AlertSeverity.HIGH
        assert cpu_alert.status == AlertStatus.ACTIVE
        assert cpu_alert.current_value == 85.0
        assert cpu_alert.threshold_value == 80.0

        memory_alert = next((a for a in new_alerts if a.metric_name == "memory_available_mb"), None)
        assert memory_alert is not None
        assert memory_alert.severity == AlertSeverity.CRITICAL

        error_alert = next((a for a in new_alerts if a.metric_name == "error_rate_percent"), None)
        assert error_alert is not None
        assert error_alert.severity == AlertSeverity.MEDIUM

        # 测试告警确认
        assert alert_manager.acknowledge_alert(cpu_alert.id, "admin")
        active_alerts = alert_manager.get_active_alerts()
        acknowledged_alerts = [
            a for a in alert_manager.alerts.values() if a.status == AlertStatus.ACKNOWLEDGED
        ]
        assert len(acknowledged_alerts) == 1

        # 测试告警抑制
        assert alert_manager.suppress_alert(memory_alert.id, 30)  # 抑制30分钟
        suppressed_alerts = [
            a for a in alert_manager.alerts.values() if a.status == AlertStatus.SUPPRESSED
        ]
        assert len(suppressed_alerts) == 1

        # 测试告警解决
        resolved_metrics = [
            MetricPoint(
                "cpu_usage_percent", 70.0, datetime.now(), MetricType.GAUGE, {"core": "total"}
            ),
            MetricPoint("memory_available_mb", 200.0, datetime.now(), MetricType.GAUGE),
            MetricPoint(
                "error_rate_percent", 2.0, datetime.now(), MetricType.GAUGE, {"service": "api"}
            ),
        ]

        alert_manager.check_alerts(resolved_metrics)

        # 验证告警统计
        stats = alert_manager.get_alert_stats()
        assert stats["total_alerts"] >= 3
        assert stats["resolved_alerts"] >= 1  # 至少有一个被解决
        assert stats["rules_count"] == 3

    def test_distributed_tracing(self, tracer):
        """测试分布式追踪"""
        # 测试基本跨度操作
        span1 = tracer.start_span("http_request", "web_service")
        span1.set_tag("http.method", "GET")
        span1.set_tag("http.url", "/api/users")
        span1.add_log("info", "Request started")

        # 创建子跨度
        span2 = tracer.start_span("database_query", "db_service", parent_span=span1)
        span2.set_tag("db.statement", "SELECT * FROM users")
        span2.add_log("debug", "Query executed")

        time.sleep(0.01)  # 模拟处理时间

        # 结束子跨度
        tracer.finish_span(span2)

        # 创建另一个子跨度
        span3 = tracer.start_span("cache_lookup", "cache_service", parent_span=span1)
        span3.set_tag("cache.key", "users:all")
        span3.add_log("info", "Cache miss")

        time.sleep(0.005)  # 模拟缓存查询

        tracer.finish_span(span3)

        # 结束根跨度
        span1.add_log("info", "Request completed")
        tracer.finish_span(span1)

        # 验证追踪数据
        trace_spans = tracer.get_trace_spans(span1.trace_id)
        assert len(trace_spans) == 3

        # 验证跨度关系
        root_span = next((s for s in trace_spans if s.parent_span_id is None), None)
        assert root_span is not None
        assert root_span.span_id == span1.span_id

        child_spans = [s for s in trace_spans if s.parent_span_id == span1.span_id]
        assert len(child_spans) == 2

        # 验证跨度数据
        db_span = next((s for s in child_spans if s.operation_name == "database_query"), None)
        assert db_span is not None
        assert db_span.service_name == "db_service"
        assert db_span.status == TraceStatus.FINISHED
        assert db_span.duration is not None
        assert db_span.duration > 0
        assert "db.statement" in db_span.tags
        assert len(db_span.logs) == 1

        cache_span = next((s for s in child_spans if s.operation_name == "cache_lookup"), None)
        assert cache_span is not None
        assert cache_span.service_name == "cache_service"
        assert "cache.key" in cache_span.tags

        # 测试上下文管理器
        with tracer.span("api_call", "api_service") as span:
            span.set_tag("api.version", "v1")
            span.add_log("info", "API call started")
            time.sleep(0.01)

        # 验证上下文管理器创建的跨度
        api_spans = [s for s in tracer.spans.values() if s.operation_name == "api_call"]
        assert len(api_spans) == 1
        assert api_spans[0].status == TraceStatus.FINISHED
        assert api_spans[0].duration is not None

        # 测试错误跨度
        try:
            with tracer.span("error_operation", "error_service") as span:
                span.add_log("error", "Something went wrong")
                raise RuntimeError("Test error")
        except RuntimeError:
            pass

        error_spans = [s for s in tracer.spans.values() if s.operation_name == "error_operation"]
        assert len(error_spans) == 1
        assert error_spans[0].status == TraceStatus.ERROR
        assert error_spans[0].error == "Test error"

        # 验证追踪统计
        stats = tracer.get_trace_stats()
        assert stats["total_spans"] >= 5
        assert stats["finished_spans"] >= 4
        assert stats["avg_duration_ms"] > 0
        assert "web_service" in stats["service_counts"]
        assert "db_service" in stats["service_counts"]


class TestMonitoringLoggingIntegration:
    """监控和日志系统集成测试"""

    @pytest.fixture
    def temp_dir(self):
        temp_dir = tempfile.mkdtemp()
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def monitoring_system(self, temp_dir):
        """创建完整的监控系统"""
        # 创建组件
        log_handler = MockLogHandler()
        metrics_collector = MockMetricsCollector()
        alert_manager = MockAlertManager()
        tracer = MockTracer()
        system_monitor = MockSystemMonitor(metrics_collector)
        log_rotator = MockLogRotator(temp_dir)

        # 配置告警规则
        alert_manager.add_alert_rule(
            "high_cpu", "system.cpu.usage_percent", "gt", 80.0, AlertSeverity.HIGH
        )
        alert_manager.add_alert_rule(
            "high_memory", "system.memory.usage_percent", "gt", 90.0, AlertSeverity.CRITICAL
        )
        alert_manager.add_alert_rule(
            "high_error_rate", "application.error_rate", "gte", 5.0, AlertSeverity.MEDIUM
        )

        return {
            "log_handler": log_handler,
            "metrics_collector": metrics_collector,
            "alert_manager": alert_manager,
            "tracer": tracer,
            "system_monitor": system_monitor,
            "log_rotator": log_rotator,
        }

    def test_end_to_end_monitoring_workflow(self, monitoring_system):
        """测试端到端监控工作流"""
        log_handler = monitoring_system["log_handler"]
        metrics_collector = monitoring_system["metrics_collector"]
        alert_manager = monitoring_system["alert_manager"]
        tracer = monitoring_system["tracer"]
        system_monitor = monitoring_system["system_monitor"]

        # 设置日志记录器
        logger = logging.getLogger("integration_test")
        logger.setLevel(logging.DEBUG)
        logger.addHandler(log_handler)

        # 启动系统监控
        system_monitor.start_monitoring()

        try:
            # 模拟应用程序工作流
            with tracer.span("user_request", "web_service") as request_span:
                request_span.set_tag("http.method", "POST")
                request_span.set_tag("http.url", "/api/orders")
                request_span.set_tag("user.id", "user123")

                # 记录请求开始日志
                logger.info(
                    "Processing user request",
                    extra={
                        "trace_id": request_span.trace_id,
                        "span_id": request_span.span_id,
                        "user_id": "user123",
                        "request_id": "req789",
                    },
                )

                # 增加请求计数器
                metrics_collector.counter(
                    "requests_total",
                    1.0,
                    {"method": "POST", "endpoint": "/api/orders", "status": "200"},
                )

                # 模拟数据库操作
                with tracer.span("database_operation", "db_service") as db_span:
                    db_span.set_tag("db.type", "postgresql")
                    db_span.set_tag("db.statement", "INSERT INTO orders ...")

                    # 记录数据库操作时间
                    with metrics_collector.timer(
                        "database_query_duration", {"operation": "insert"}
                    ):
                        time.sleep(0.02)  # 模拟数据库操作

                    logger.debug(
                        "Database operation completed",
                        extra={
                            "trace_id": request_span.trace_id,
                            "span_id": db_span.span_id,
                            "operation": "insert",
                            "table": "orders",
                        },
                    )

                # 模拟缓存操作
                with tracer.span("cache_operation", "cache_service") as cache_span:
                    cache_span.set_tag("cache.type", "redis")
                    cache_span.set_tag("cache.operation", "set")

                    # 记录缓存命中率
                    metrics_collector.gauge("cache_hit_rate", 0.85, {"cache": "orders"})

                    time.sleep(0.005)  # 模拟缓存操作

                # 模拟业务逻辑处理
                with tracer.span("business_logic", "app_service") as business_span:
                    business_span.set_tag("operation", "order_processing")

                    # 记录业务指标
                    metrics_collector.counter("orders_processed", 1.0, {"status": "success"})
                    metrics_collector.histogram("order_value", 99.99, {"currency": "USD"})

                    # 模拟处理时间
                    time.sleep(0.01)

                # 记录请求完成日志
                logger.info(
                    "Request processed successfully",
                    extra={
                        "trace_id": request_span.trace_id,
                        "span_id": request_span.span_id,
                        "user_id": "user123",
                        "request_id": "req789",
                        "processing_time_ms": 50,
                    },
                )

            # 等待系统监控收集一些数据
            time.sleep(2.0)

            # 模拟高负载情况触发告警
            high_load_metrics = [
                MetricPoint("system.cpu.usage_percent", 85.0, datetime.now(), MetricType.GAUGE),
                MetricPoint("system.memory.usage_percent", 95.0, datetime.now(), MetricType.GAUGE),
                MetricPoint("application.error_rate", 8.0, datetime.now(), MetricType.GAUGE),
            ]

            # 检查告警
            alerts = alert_manager.check_alerts(high_load_metrics)

            # 验证端到端工作流结果

            # 1. 验证日志记录
            all_logs = log_handler.get_logs()
            assert len(all_logs) >= 4  # 至少4条日志

            traced_logs = log_handler.get_logs(trace_id=request_span.trace_id)
            assert len(traced_logs) >= 3  # 请求开始、数据库操作、请求完成

            # 2. 验证指标收集
            request_count = metrics_collector.get_counter_value(
                "requests_total", {"method": "POST", "endpoint": "/api/orders", "status": "200"}
            )
            assert request_count == 1.0

            cache_hit_rate = metrics_collector.get_gauge_value(
                "cache_hit_rate", {"cache": "orders"}
            )
            assert cache_hit_rate == 0.85

            db_timer_stats = metrics_collector.get_timer_stats(
                "database_query_duration", {"operation": "insert"}
            )
            assert db_timer_stats["count"] == 1
            assert db_timer_stats["min"] >= 20  # 至少20ms

            # 3. 验证分布式追踪
            trace_spans = tracer.get_trace_spans(request_span.trace_id)
            assert len(trace_spans) == 4  # 请求、数据库、缓存、业务逻辑

            # 验证跨度层次结构
            root_spans = [s for s in trace_spans if s.parent_span_id is None]
            assert len(root_spans) == 1
            assert root_spans[0].operation_name == "user_request"

            child_spans = [s for s in trace_spans if s.parent_span_id == request_span.span_id]
            assert len(child_spans) == 3

            # 4. 验证告警生成
            assert len(alerts) == 3  # CPU、内存、错误率告警

            cpu_alert = next((a for a in alerts if "cpu" in a.rule_id), None)
            assert cpu_alert is not None
            assert cpu_alert.severity == AlertSeverity.HIGH

            memory_alert = next((a for a in alerts if "memory" in a.rule_id), None)
            assert memory_alert is not None
            assert memory_alert.severity == AlertSeverity.CRITICAL

            # 5. 验证系统监控指标
            system_metrics = metrics_collector.get_all_metrics()
            system_cpu_metrics = [m for m in system_metrics if m.name.startswith("system.cpu")]
            system_memory_metrics = [
                m for m in system_metrics if m.name.startswith("system.memory")
            ]

            assert len(system_cpu_metrics) > 0
            assert len(system_memory_metrics) > 0

        finally:
            system_monitor.stop_monitoring()

    def test_log_rotation_and_archival(self, monitoring_system, temp_dir):
        """测试日志轮转和归档"""
        log_rotator = monitoring_system["log_rotator"]

        # 设置较小的文件大小限制用于测试
        log_rotator.max_file_size = 1024  # 1KB
        log_rotator.max_files = 3

        # 生成大量日志数据
        for i in range(100):
            log_entry = LogEntry(
                timestamp=datetime.now(),
                level=LogLevel.INFO,
                logger_name="test_logger",
                message=f"Test log message {i} with some additional content to make it longer",
                module="test_module",
                function="test_function",
                line_number=i + 1,
                thread_id=threading.get_ident(),
                process_id=os.getpid(),
                extra_data={"iteration": i, "batch": i // 10},
            )
            log_rotator.write_log(log_entry)

        # 验证日志文件轮转
        log_files = log_rotator.get_log_files()
        assert len(log_files) <= log_rotator.max_files + 1  # +1 for current file

        # 验证压缩文件存在
        compressed_files = [f for f in log_files if f.suffix == ".gz"]
        assert len(compressed_files) > 0

        # 验证日志内容可以读取
        total_logs_read = 0
        for log_file in log_files:
            logs = log_rotator.read_logs(log_file, limit=50)
            total_logs_read += len(logs)

            # 验证日志格式正确
            for log in logs:
                assert isinstance(log, LogEntry)
                assert log.logger_name == "test_logger"
                assert "Test log message" in log.message

        # 验证读取到的日志数量合理
        assert total_logs_read > 0
        assert total_logs_read <= 100  # 不应该超过写入的数量

    def test_performance_monitoring_under_load(self, monitoring_system):
        """测试高负载下的性能监控"""
        metrics_collector = monitoring_system["metrics_collector"]
        tracer = monitoring_system["tracer"]
        alert_manager = monitoring_system["alert_manager"]

        # 配置性能告警规则
        alert_manager.add_alert_rule(
            "high_response_time", "response_time_p95", "gt", 1000.0, AlertSeverity.HIGH
        )
        alert_manager.add_alert_rule(
            "high_throughput", "requests_per_second", "gt", 1000.0, AlertSeverity.MEDIUM
        )

        # 模拟高并发请求
        def simulate_request(request_id: int) -> dict[str, Any]:
            with tracer.span(f"request_{request_id}", "load_test_service") as span:
                span.set_tag("request.id", str(request_id))
                span.set_tag("test.type", "load_test")

                # 模拟不同的响应时间
                response_time = random.uniform(10, 500)  # 10-500ms
                time.sleep(response_time / 1000)

                # 记录指标
                metrics_collector.histogram("response_time_ms", response_time, {"service": "api"})
                metrics_collector.counter(
                    "requests_total", 1.0, {"service": "api", "status": "200"}
                )

                # 随机生成一些错误
                if random.random() < 0.05:  # 5% 错误率
                    metrics_collector.counter(
                        "errors_total", 1.0, {"service": "api", "type": "timeout"}
                    )
                    span.set_tag("error", "true")
                    return {"status": "error", "response_time": response_time}

                return {"status": "success", "response_time": response_time}

        # 使用线程池模拟并发请求
        start_time = time.time()
        num_requests = 100

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(simulate_request, i) for i in range(num_requests)]
            results = [future.result() for future in as_completed(futures)]

        end_time = time.time()
        total_duration = end_time - start_time

        # 计算性能指标
        successful_requests = len([r for r in results if r["status"] == "success"])
        error_requests = len([r for r in results if r["status"] == "error"])
        requests_per_second = num_requests / total_duration
        error_rate = (error_requests / num_requests) * 100

        # 记录聚合指标
        metrics_collector.gauge("requests_per_second", requests_per_second, {"service": "api"})
        metrics_collector.gauge("error_rate_percent", error_rate, {"service": "api"})

        # 计算响应时间统计
        response_times = [r["response_time"] for r in results]
        p95_response_time = sorted(response_times)[int(len(response_times) * 0.95)]
        metrics_collector.gauge("response_time_p95", p95_response_time, {"service": "api"})

        # 检查性能告警
        performance_metrics = [
            MetricPoint(
                "response_time_p95",
                p95_response_time,
                datetime.now(),
                MetricType.GAUGE,
                {"service": "api"},
            ),
            MetricPoint(
                "requests_per_second",
                requests_per_second,
                datetime.now(),
                MetricType.GAUGE,
                {"service": "api"},
            ),
        ]

        alerts = alert_manager.check_alerts(performance_metrics)

        # 验证性能监控结果

        # 1. 验证请求处理
        assert successful_requests + error_requests == num_requests
        assert requests_per_second > 0

        # 2. 验证指标收集
        response_time_stats = metrics_collector.get_histogram_stats(
            "response_time_ms", {"service": "api"}
        )
        assert response_time_stats["count"] == num_requests
        assert response_time_stats["min"] >= 10
        assert response_time_stats["max"] <= 500

        request_count = metrics_collector.get_counter_value(
            "requests_total", {"service": "api", "status": "200"}
        )
        assert request_count == successful_requests

        if error_requests > 0:
            error_count = metrics_collector.get_counter_value(
                "errors_total", {"service": "api", "type": "timeout"}
            )
            assert error_count == error_requests

        # 3. 验证分布式追踪
        all_spans = list(tracer.spans.values())
        load_test_spans = [s for s in all_spans if s.service_name == "load_test_service"]
        assert len(load_test_spans) == num_requests

        # 验证跨度完成
        finished_spans = [
            s for s in load_test_spans if s.status in [TraceStatus.FINISHED, TraceStatus.ERROR]
        ]
        assert len(finished_spans) == num_requests

        # 4. 验证性能告警（如果触发）
        if p95_response_time > 1000.0:
            response_time_alerts = [a for a in alerts if "response_time" in a.rule_id]
            assert len(response_time_alerts) > 0

        if requests_per_second > 1000.0:
            throughput_alerts = [a for a in alerts if "throughput" in a.rule_id]
            assert len(throughput_alerts) > 0

        # 5. 验证追踪统计
        trace_stats = tracer.get_trace_stats()
        assert trace_stats["total_spans"] >= num_requests
        assert trace_stats["finished_spans"] >= successful_requests

        print("Performance test completed:")
        print(f"  - Requests: {num_requests}")
        print(f"  - Success rate: {(successful_requests / num_requests) * 100:.1f}%")
        print(f"  - Requests/sec: {requests_per_second:.1f}")
        print(f"  - P95 response time: {p95_response_time:.1f}ms")
        print(f"  - Alerts generated: {len(alerts)}")

    def test_alert_escalation_and_notification(self, monitoring_system):
        """测试告警升级和通知机制"""
        alert_manager = monitoring_system["alert_manager"]
        metrics_collector = monitoring_system["metrics_collector"]

        # 设置告警升级规则
        alert_manager.add_alert_rule(
            "cpu_warning", "cpu_usage_percent", "gt", 80.0, AlertSeverity.MEDIUM
        )
        alert_manager.add_alert_rule(
            "cpu_critical", "cpu_usage_percent", "gt", 95.0, AlertSeverity.CRITICAL
        )
        alert_manager.add_alert_rule(
            "memory_high", "memory_usage_percent", "gt", 90.0, AlertSeverity.HIGH
        )

        # 设置通知处理器
        notifications_sent = []

        def notification_handler(alert: Alert):
            notifications_sent.append(
                {
                    "alert_id": alert.id,
                    "severity": alert.severity,
                    "metric": alert.metric_name,
                    "value": alert.current_value,
                    "timestamp": alert.created_at,
                }
            )

        alert_manager.add_notification_handler(notification_handler)

        # 模拟逐步升级的系统负载
        test_scenarios = [
            {"cpu": 85.0, "memory": 75.0, "expected_alerts": 1},  # CPU 警告
            {"cpu": 97.0, "memory": 85.0, "expected_alerts": 2},  # CPU 严重 + 警告
            {"cpu": 98.0, "memory": 92.0, "expected_alerts": 3},  # CPU 严重 + 内存高 + CPU 警告
        ]

        all_alerts = []
        for i, scenario in enumerate(test_scenarios):
            # 记录指标
            cpu_metric = MetricPoint(
                "cpu_usage_percent",
                scenario["cpu"],
                datetime.now(),
                MetricType.GAUGE,
                {"host": "test-server"},
            )
            memory_metric = MetricPoint(
                "memory_usage_percent",
                scenario["memory"],
                datetime.now(),
                MetricType.GAUGE,
                {"host": "test-server"},
            )

            # 检查告警
            scenario_alerts = alert_manager.check_alerts([cpu_metric, memory_metric])
            all_alerts.extend(scenario_alerts)

            # 验证告警数量
            active_alerts = alert_manager.get_active_alerts()
            assert len(active_alerts) >= scenario["expected_alerts"], f"Scenario {i + 1} failed"

            time.sleep(0.1)  # 模拟时间间隔

        # 验证告警升级
        cpu_alerts = [a for a in all_alerts if "cpu" in a.rule_id]
        assert len(cpu_alerts) >= 2  # 应该有警告和严重两个级别

        # 验证严重级别告警存在
        critical_alerts = [a for a in all_alerts if a.severity == AlertSeverity.CRITICAL]
        assert len(critical_alerts) > 0

        # 验证通知发送
        assert len(notifications_sent) > 0
        critical_notifications = [
            n for n in notifications_sent if n["severity"] == AlertSeverity.CRITICAL
        ]
        assert len(critical_notifications) > 0

        # 测试告警确认
        if critical_alerts:
            alert_id = critical_alerts[0].id
            success = alert_manager.acknowledge_alert(alert_id, "test_user")
            assert success

            # 验证告警状态更新
            acknowledged_alert = next(
                (a for a in alert_manager.active_alerts.values() if a.id == alert_id), None
            )
            assert acknowledged_alert is not None
            assert acknowledged_alert.status == AlertStatus.ACKNOWLEDGED

        # 测试告警抑制
        if len(all_alerts) > 1:
            alert_id = all_alerts[1].id
            success = alert_manager.suppress_alert(alert_id, 30)  # 抑制30分钟
            assert success

            suppressed_alert = next(
                (a for a in alert_manager.active_alerts.values() if a.id == alert_id), None
            )
            assert suppressed_alert is not None
            assert suppressed_alert.status == AlertStatus.SUPPRESSED

    def test_distributed_trace_correlation(self, monitoring_system):
        """测试分布式追踪关联和分析"""
        tracer = monitoring_system["tracer"]
        log_handler = monitoring_system["log_handler"]
        metrics_collector = monitoring_system["metrics_collector"]

        # 模拟分布式服务调用链
        def simulate_service_call(
            service_name: str, operation: str, parent_span: TraceSpan | None = None
        ) -> TraceSpan:
            with tracer.span(operation, service_name) as span:
                span.set_tag("service.name", service_name)
                span.set_tag("operation.type", operation)

                # 模拟服务处理时间
                processing_time = random.uniform(10, 100)
                time.sleep(processing_time / 1000)

                # 记录日志（带追踪信息）
                log_entry = LogEntry(
                    timestamp=datetime.now(),
                    level=LogLevel.INFO,
                    logger_name=f"{service_name}.{operation}",
                    message=f"Processing {operation} in {service_name}",
                    module=service_name,
                    function=operation,
                    line_number=100,
                    thread_id=threading.get_ident(),
                    process_id=os.getpid(),
                    trace_id=span.trace_id,
                    span_id=span.span_id,
                )
                log_handler.logs.append(log_entry)

                # 记录指标
                metrics_collector.histogram(
                    f"{service_name}_processing_time",
                    processing_time,
                    {"service": service_name, "operation": operation},
                )

                # 模拟可能的错误
                if random.random() < 0.1:  # 10% 错误率
                    error_msg = f"Error in {service_name}.{operation}"
                    span.add_log("ERROR", error_msg)

                    error_log = LogEntry(
                        timestamp=datetime.now(),
                        level=LogLevel.ERROR,
                        logger_name=f"{service_name}.{operation}",
                        message=error_msg,
                        module=service_name,
                        function=operation,
                        line_number=105,
                        thread_id=threading.get_ident(),
                        process_id=os.getpid(),
                        trace_id=span.trace_id,
                        span_id=span.span_id,
                        exception_info="Simulated error for testing",
                    )
                    log_handler.logs.append(error_log)

                    raise Exception(error_msg)

                return span

        # 模拟复杂的服务调用链
        trace_results = []
        for i in range(5):
            try:
                # API Gateway -> User Service -> Database
                with tracer.span("handle_request", "api_gateway") as root_span:
                    root_span.set_tag("request.id", f"req_{i}")
                    root_span.set_tag("user.id", f"user_{i % 3}")

                    # 调用用户服务
                    user_span = simulate_service_call("user_service", "get_user_info", root_span)

                    # 调用数据库服务
                    db_span = simulate_service_call("database", "query_user", user_span)

                    # 调用缓存服务
                    cache_span = simulate_service_call("cache", "get_cached_data", root_span)

                    trace_results.append(
                        {
                            "trace_id": root_span.trace_id,
                            "status": "success",
                            "spans": [root_span, user_span, db_span, cache_span],
                        }
                    )

            except Exception as e:
                trace_results.append(
                    {
                        "trace_id": root_span.trace_id if "root_span" in locals() else "unknown",
                        "status": "error",
                        "error": str(e),
                    }
                )

        # 验证追踪数据收集
        all_spans = list(tracer.spans.values())
        assert len(all_spans) > 0

        # 验证追踪关联
        trace_ids = set(span.trace_id for span in all_spans)
        assert len(trace_ids) >= 3  # 至少应该有几个不同的追踪

        # 验证服务调用链完整性
        for trace_id in trace_ids:
            trace_spans = tracer.get_trace_spans(trace_id)
            if len(trace_spans) > 1:
                # 验证父子关系
                root_spans = [s for s in trace_spans if s.parent_span_id is None]
                assert len(root_spans) == 1  # 每个追踪应该只有一个根跨度

                # 验证服务调用顺序
                services_in_trace = set(s.service_name for s in trace_spans)
                expected_services = {"api_gateway", "user_service", "database", "cache"}
                assert services_in_trace.issubset(expected_services)

        # 验证日志与追踪关联
        traced_logs = [log for log in log_handler.logs if log.trace_id is not None]
        assert len(traced_logs) > 0

        # 验证日志追踪ID匹配
        log_trace_ids = set(log.trace_id for log in traced_logs if log.trace_id)
        span_trace_ids = set(span.trace_id for span in all_spans)
        assert log_trace_ids.issubset(span_trace_ids)

        # 验证错误追踪
        error_spans = [s for s in all_spans if s.status == TraceStatus.ERROR]
        error_logs = [log for log in traced_logs if log.level == LogLevel.ERROR]

        if error_spans:
            # 验证错误跨度有对应的错误日志
            error_trace_ids = set(s.trace_id for s in error_spans)
            error_log_trace_ids = set(log.trace_id for log in error_logs if log.trace_id)
            assert len(error_trace_ids.intersection(error_log_trace_ids)) > 0

        # 验证性能指标关联
        processing_metrics = metrics_collector.get_all_metrics()
        service_metrics = [m for m in processing_metrics if "processing_time" in m.name]
        assert len(service_metrics) > 0

        # 验证追踪统计
        trace_stats = tracer.get_trace_stats()
        assert trace_stats["total_spans"] > 0
        assert trace_stats["total_traces"] > 0

        print("Distributed tracing test completed:")
        print(f"  - Total traces: {trace_stats['total_traces']}")
        print(f"  - Total spans: {trace_stats['total_spans']}")
        print(f"  - Error spans: {len(error_spans)}")
        print(f"  - Traced logs: {len(traced_logs)}")

    def test_log_aggregation_and_search(self, monitoring_system):
        """测试日志聚合和搜索功能"""
        log_handler = monitoring_system["log_handler"]

        # 生成多样化的测试日志
        test_scenarios = [
            {
                "service": "auth_service",
                "level": LogLevel.INFO,
                "message": "User login successful",
                "user_id": "user_123",
            },
            {
                "service": "auth_service",
                "level": LogLevel.WARNING,
                "message": "Failed login attempt",
                "user_id": "user_456",
            },
            {
                "service": "payment_service",
                "level": LogLevel.INFO,
                "message": "Payment processed",
                "user_id": "user_123",
            },
            {
                "service": "payment_service",
                "level": LogLevel.ERROR,
                "message": "Payment failed",
                "user_id": "user_789",
            },
            {
                "service": "order_service",
                "level": LogLevel.INFO,
                "message": "Order created",
                "user_id": "user_123",
            },
            {
                "service": "order_service",
                "level": LogLevel.ERROR,
                "message": "Order validation failed",
                "user_id": "user_456",
            },
            {
                "service": "notification_service",
                "level": LogLevel.INFO,
                "message": "Email sent",
                "user_id": "user_123",
            },
            {
                "service": "notification_service",
                "level": LogLevel.WARNING,
                "message": "SMS delivery delayed",
                "user_id": "user_789",
            },
        ]

        # 生成日志条目
        base_time = datetime.now()
        for i, scenario in enumerate(test_scenarios):
            log_entry = LogEntry(
                timestamp=base_time + timedelta(seconds=i),
                level=scenario["level"],
                logger_name=scenario["service"],
                message=scenario["message"],
                module=scenario["service"].split("_")[0],
                function="process_request",
                line_number=50 + i,
                thread_id=threading.get_ident(),
                process_id=os.getpid(),
                trace_id=f"trace_{i // 2}",  # 每两个日志共享一个追踪ID
                user_id=scenario["user_id"],
                session_id=f"session_{scenario['user_id'][-3:]}",
                extra_data={"service": scenario["service"], "environment": "test"},
            )
            log_handler.logs.append(log_entry)

        # 测试按级别过滤
        error_logs = log_handler.get_logs(level=LogLevel.ERROR)
        assert len(error_logs) == 2  # payment_service 和 order_service 各一个错误

        warning_logs = log_handler.get_logs(level=LogLevel.WARNING)
        assert len(warning_logs) == 2  # auth_service 和 notification_service 各一个警告

        info_logs = log_handler.get_logs(level=LogLevel.INFO)
        assert len(info_logs) == 4  # 四个信息级别日志

        # 测试按服务过滤
        auth_logs = log_handler.get_logs(logger_name="auth_service")
        assert len(auth_logs) == 2

        payment_logs = log_handler.get_logs(logger_name="payment_service")
        assert len(payment_logs) == 2

        # 测试按追踪ID过滤
        trace_0_logs = log_handler.get_logs(trace_id="trace_0")
        assert len(trace_0_logs) == 2  # 前两个日志

        trace_1_logs = log_handler.get_logs(trace_id="trace_1")
        assert len(trace_1_logs) == 2  # 第3、4个日志

        # 测试复合过滤
        user_123_logs = [log for log in log_handler.logs if log.user_id == "user_123"]
        assert len(user_123_logs) == 4  # user_123 的所有日志

        user_123_errors = [log for log in user_123_logs if log.level == LogLevel.ERROR]
        assert len(user_123_errors) == 0  # user_123 没有错误日志

        user_456_logs = [log for log in log_handler.logs if log.user_id == "user_456"]
        user_456_errors = [log for log in user_456_logs if log.level == LogLevel.ERROR]
        assert len(user_456_errors) == 1  # user_456 有一个错误日志

        # 测试时间范围过滤
        mid_time = base_time + timedelta(seconds=4)
        recent_logs = [log for log in log_handler.logs if log.timestamp >= mid_time]
        assert len(recent_logs) == 4  # 后半部分的日志

        # 测试日志聚合统计
        log_stats = {
            "total_logs": len(log_handler.logs),
            "by_level": {},
            "by_service": {},
            "by_user": {},
            "error_rate": 0,
        }

        # 按级别统计
        for log in log_handler.logs:
            level_str = log.level.value
            log_stats["by_level"][level_str] = log_stats["by_level"].get(level_str, 0) + 1

        # 按服务统计
        for log in log_handler.logs:
            service = log.logger_name
            log_stats["by_service"][service] = log_stats["by_service"].get(service, 0) + 1

        # 按用户统计
        for log in log_handler.logs:
            if log.user_id:
                log_stats["by_user"][log.user_id] = log_stats["by_user"].get(log.user_id, 0) + 1

        # 计算错误率
        error_count = log_stats["by_level"].get("ERROR", 0)
        log_stats["error_rate"] = (error_count / log_stats["total_logs"]) * 100

        # 验证统计结果
        assert log_stats["total_logs"] == len(test_scenarios)
        assert log_stats["by_level"]["ERROR"] == 2
        assert log_stats["by_level"]["WARNING"] == 2
        assert log_stats["by_level"]["INFO"] == 4
        assert log_stats["error_rate"] == 25.0  # 2/8 = 25%

        # 验证服务分布
        assert len(log_stats["by_service"]) == 4  # 四个不同的服务
        for service_count in log_stats["by_service"].values():
            assert service_count == 2  # 每个服务2条日志

        # 验证用户分布
        assert len(log_stats["by_user"]) == 3  # 三个不同的用户
        assert log_stats["by_user"]["user_123"] == 4  # user_123 最活跃

        print("Log aggregation test completed:")
        print(f"  - Total logs: {log_stats['total_logs']}")
        print(f"  - Error rate: {log_stats['error_rate']:.1f}%")
        print(f"  - Services: {len(log_stats['by_service'])}")
        print(f"  - Users: {len(log_stats['by_user'])}")

    def test_system_health_dashboard(self, monitoring_system):
        """测试系统健康仪表板数据集成"""
        metrics_collector = monitoring_system["metrics_collector"]
        alert_manager = monitoring_system["alert_manager"]
        tracer = monitoring_system["tracer"]
        log_handler = monitoring_system["log_handler"]

        # 设置健康检查告警规则
        alert_manager.add_alert_rule(
            "high_error_rate", "error_rate_percent", "gt", 5.0, AlertSeverity.HIGH
        )
        alert_manager.add_alert_rule(
            "slow_response", "avg_response_time", "gt", 1000.0, AlertSeverity.MEDIUM
        )
        alert_manager.add_alert_rule(
            "low_throughput", "requests_per_minute", "lt", 10.0, AlertSeverity.MEDIUM
        )

        # 模拟系统运行数据
        dashboard_data = {
            "timestamp": datetime.now(),
            "services": {},
            "overall_health": "unknown",
            "alerts": [],
            "key_metrics": {},
            "trace_summary": {},
            "log_summary": {},
        }

        # 模拟多个服务的运行数据
        services = ["api_gateway", "user_service", "payment_service", "order_service"]

        for service in services:
            # 生成服务指标
            request_count = random.randint(50, 200)
            error_count = random.randint(0, 10)
            total_response_time = random.uniform(500, 2000) * request_count

            # 计算派生指标
            error_rate = (error_count / request_count) * 100 if request_count > 0 else 0
            avg_response_time = total_response_time / request_count if request_count > 0 else 0
            requests_per_minute = request_count  # 假设是1分钟内的数据

            # 记录指标
            metrics_collector.counter(
                f"{service}_requests_total", request_count, {"service": service}
            )
            metrics_collector.counter(f"{service}_errors_total", error_count, {"service": service})
            metrics_collector.gauge(
                f"{service}_error_rate_percent", error_rate, {"service": service}
            )
            metrics_collector.gauge(
                f"{service}_avg_response_time", avg_response_time, {"service": service}
            )
            metrics_collector.gauge(
                f"{service}_requests_per_minute", requests_per_minute, {"service": service}
            )

            # 生成追踪数据
            for i in range(random.randint(10, 30)):
                with tracer.span(f"operation_{i}", service) as span:
                    span.set_tag("service.name", service)
                    processing_time = random.uniform(10, 200)
                    time.sleep(processing_time / 10000)  # 很短的延迟

                    if random.random() < (error_count / request_count):
                        span.finish(error="Simulated error")
                    else:
                        span.finish()

            # 生成日志数据
            for i in range(random.randint(20, 50)):
                level = (
                    LogLevel.ERROR
                    if random.random() < (error_count / request_count)
                    else LogLevel.INFO
                )
                log_entry = LogEntry(
                    timestamp=datetime.now() - timedelta(seconds=random.randint(0, 3600)),
                    level=level,
                    logger_name=service,
                    message=f"Service operation {i}",
                    module=service,
                    function="handle_request",
                    line_number=100 + i,
                    thread_id=threading.get_ident(),
                    process_id=os.getpid(),
                    extra_data={"service": service},
                )
                log_handler.logs.append(log_entry)

            # 收集服务健康数据
            dashboard_data["services"][service] = {
                "status": "healthy"
                if error_rate < 5.0 and avg_response_time < 1000
                else "degraded",
                "request_count": request_count,
                "error_count": error_count,
                "error_rate": error_rate,
                "avg_response_time": avg_response_time,
                "requests_per_minute": requests_per_minute,
            }

        # 检查告警
        all_metrics = metrics_collector.get_all_metrics()
        alerts = alert_manager.check_alerts(all_metrics)
        dashboard_data["alerts"] = [
            {
                "id": alert.id,
                "severity": alert.severity.value,
                "metric": alert.metric_name,
                "current_value": alert.current_value,
                "threshold": alert.threshold_value,
                "service": alert.tags.get("service", "unknown"),
            }
            for alert in alerts
        ]

        # 计算整体健康状态
        healthy_services = len(
            [s for s in dashboard_data["services"].values() if s["status"] == "healthy"]
        )
        total_services = len(dashboard_data["services"])
        health_ratio = healthy_services / total_services

        if health_ratio >= 0.9 and len(alerts) == 0:
            dashboard_data["overall_health"] = "healthy"
        elif (
            health_ratio >= 0.7
            and len([a for a in alerts if a["severity"] in ["high", "critical"]]) == 0
        ):
            dashboard_data["overall_health"] = "warning"
        else:
            dashboard_data["overall_health"] = "critical"

        # 计算关键指标汇总
        total_requests = sum(s["request_count"] for s in dashboard_data["services"].values())
        total_errors = sum(s["error_count"] for s in dashboard_data["services"].values())
        overall_error_rate = (total_errors / total_requests) * 100 if total_requests > 0 else 0
        avg_response_time = (
            sum(
                s["avg_response_time"] * s["request_count"]
                for s in dashboard_data["services"].values()
            )
            / total_requests
            if total_requests > 0
            else 0
        )

        dashboard_data["key_metrics"] = {
            "total_requests": total_requests,
            "total_errors": total_errors,
            "overall_error_rate": overall_error_rate,
            "avg_response_time": avg_response_time,
            "healthy_services": healthy_services,
            "total_services": total_services,
            "health_ratio": health_ratio,
        }

        # 追踪数据汇总
        trace_stats = tracer.get_trace_stats()
        dashboard_data["trace_summary"] = {
            "total_traces": trace_stats["total_traces"],
            "total_spans": trace_stats["total_spans"],
            "finished_spans": trace_stats["finished_spans"],
            "error_spans": trace_stats["error_spans"],
            "avg_span_duration": trace_stats["avg_span_duration"],
        }

        # 日志数据汇总
        log_levels = {}
        for log in log_handler.logs:
            level = log.level.value
            log_levels[level] = log_levels.get(level, 0) + 1

        dashboard_data["log_summary"] = {
            "total_logs": len(log_handler.logs),
            "by_level": log_levels,
            "error_logs": log_levels.get("ERROR", 0),
            "warning_logs": log_levels.get("WARNING", 0),
        }

        # 验证仪表板数据完整性
        assert dashboard_data["overall_health"] in ["healthy", "warning", "critical"]
        assert len(dashboard_data["services"]) == len(services)
        assert dashboard_data["key_metrics"]["total_requests"] > 0
        assert dashboard_data["trace_summary"]["total_spans"] > 0
        assert dashboard_data["log_summary"]["total_logs"] > 0

        # 验证服务状态评估
        for service_name, service_data in dashboard_data["services"].items():
            assert service_data["status"] in ["healthy", "degraded", "critical"]
            assert service_data["request_count"] > 0
            assert 0 <= service_data["error_rate"] <= 100
            assert service_data["avg_response_time"] > 0

        # 验证告警与健康状态的一致性
        critical_alerts = [
            a for a in dashboard_data["alerts"] if a["severity"] in ["high", "critical"]
        ]
        if dashboard_data["overall_health"] == "critical":
            assert len(critical_alerts) > 0 or health_ratio < 0.7

        # 验证指标计算准确性
        calculated_error_rate = (
            dashboard_data["key_metrics"]["total_errors"]
            / dashboard_data["key_metrics"]["total_requests"]
        ) * 100
        assert (
            abs(calculated_error_rate - dashboard_data["key_metrics"]["overall_error_rate"]) < 0.01
        )

        print("System health dashboard test completed:")
        print(f"  - Overall health: {dashboard_data['overall_health']}")
        print(f"  - Healthy services: {healthy_services}/{total_services}")
        print(f"  - Total requests: {total_requests}")
        print(f"  - Overall error rate: {overall_error_rate:.2f}%")
        print(f"  - Active alerts: {len(dashboard_data['alerts'])}")
        print(f"  - Total traces: {trace_stats['total_traces']}")
        print(f"  - Total logs: {len(log_handler.logs)}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

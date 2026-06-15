"""性能监控器接口定义
定义统一的性能监控器接口，提供完整的性能监控和报告功能。
"""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class MetricType(Enum):
    """指标类型"""

    COUNTER = "counter"  # 计数器
    GAUGE = "gauge"  # 仪表盘
    HISTOGRAM = "histogram"  # 直方图
    TIMER = "timer"  # 计时器


@dataclass
class PerformanceMetric:
    """性能指标"""

    name: str
    value: float
    metric_type: MetricType
    timestamp: datetime
    tags: dict[str, str]
    unit: str


class AlertLevel(Enum):
    """告警级别"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class PerformanceAlert:
    """性能告警"""

    metric_name: str
    level: AlertLevel
    threshold: float = 0.0
    current_value: float | None = None
    message: str = ""
    timestamp: datetime | None = None
    value: float | None = None


class IPerformanceMonitor(ABC):
    """性能监控器接口"""

    @abstractmethod
    def start_monitoring(self) -> Awaitable[bool] | bool:
        """启动监控"""

    @abstractmethod
    def stop_monitoring(self) -> Awaitable[bool] | bool:
        """停止监控"""

    @abstractmethod
    def record_metric(
        self,
        name: str,
        value: float,
        metric_type: MetricType = MetricType.GAUGE,
        tags: dict[str, str] | None = None,
        unit: str = "",
    ) -> None:
        """记录性能指标

        Args:
            name: 指标名称
            value: 指标值
            metric_type: 指标类型
            tags: 标签
            unit: 单位

        """

    @abstractmethod
    def increment_counter(
        self, name: str, value: float = 1.0, tags: dict[str, str] | None = None
    ) -> None:
        """增加计数器"""

    @abstractmethod
    def set_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """设置仪表盘值"""

    @abstractmethod
    def record_timer(self, name: str, duration: float, tags: dict[str, str] | None = None) -> Awaitable[bool] | bool:
        """记录计时器"""

    @abstractmethod
    def create_timer_context(
        self, name: str, tags: dict[str, str] | None = None
    ) -> AbstractContextManager[object]:
        """创建计时器上下文管理器"""

    @abstractmethod
    def get_metrics(
        self,
        name_pattern: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[PerformanceMetric]:
        """获取性能指标"""

    @abstractmethod
    def get_metric_summary(
        self, name: str, start_time: datetime | None = None, end_time: datetime | None = None
    ) -> dict[str, Any]:
        """获取指标摘要"""

    @abstractmethod
    def set_alert_threshold(
        self,
        metric_name: str,
        threshold: float,
        level: AlertLevel = AlertLevel.WARNING,
        condition: str = "greater_than",
        message_template: str | None = None,
        comparison: str | None = None,
    ) -> Awaitable[bool] | bool:
        """设置告警阈值

        Args:
            metric_name: 指标名称
            threshold: 阈值
            level: 告警级别
            condition: 条件(greater_than, less_than, equal_to)

        """

    @abstractmethod
    def get_alerts(
        self,
        level: AlertLevel | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[PerformanceAlert] | Awaitable[list[PerformanceAlert]]:
        """获取告警"""

    @abstractmethod
    def clear_alerts(self, metric_name: str | None = None) -> Awaitable[bool] | bool:
        """清除告警"""

    @abstractmethod
    def generate_report(
        self, start_time: datetime | None = None, end_time: datetime | None = None
    ) -> dict[str, Any] | Awaitable[dict[str, Any]]:
        """生成性能报告"""

    @abstractmethod
    def export_metrics(
        self,
        format: str = "json",
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> str | Awaitable[str | None]:
        """导出指标数据"""

    @abstractmethod
    def register_custom_collector(
        self,
        name: str,
        collector: Callable[[], dict[str, Any]],
        interval: float | None = None,
    ) -> Awaitable[bool] | bool:
        """注册自定义指标收集器"""

    @abstractmethod
    def unregister_custom_collector(self, name: str) -> Awaitable[bool] | bool:
        """注销自定义指标收集器"""

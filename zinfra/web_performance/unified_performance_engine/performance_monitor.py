"""性能监控器 - 监控整体性能状态
负责监控所有性能组件的状态，收集性能指标，生成报告和告警
核心功能:
- 指标收集：收集各组件的性能指标
- 状态监控：监控组件运行状态和健康度
- 告警管理：基于阈值的告警机制
- 报告生成：生成性能分析报告

设计原则:
- 全面监控：覆盖所有性能相关指标
- 实时性：提供实时的性能状态信息
- 可配置：支持灵活的监控配置和阈值设置
- 轻量级：监控本身不影响系统性能
"""

import logging
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from share.interfaces.i_cache_manager import ICacheManager

from ..contracts.i_optimizer import IOptimizer

PERFORMANCE_MONITOR_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class MetricType(Enum):
    """指标类型"""

    COUNTER = "counter"  # 计数器
    GAUGE = "gauge"  # 仪表盘
    HISTOGRAM = "histogram"  # 直方图
    TIMER = "timer"  # 计时器


class AlertLevel(Enum):
    """告警级别"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class ComponentHealth(Enum):
    """组件健康状态"""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class MetricValue:
    """指标值"""

    name: str
    value: float
    metric_type: MetricType
    timestamp: datetime = field(default_factory=datetime.now)
    tags: dict[str, str] = field(default_factory=dict)


@dataclass
class PerformanceAlert:
    """性能告警"""

    alert_id: str
    component: str
    metric_name: str
    level: AlertLevel
    message: str
    current_value: float
    threshold: float
    timestamp: datetime = field(default_factory=datetime.now)
    is_resolved: bool = False
    resolved_at: datetime | None = None


@dataclass
class ComponentStatus:
    """组件状态"""

    component_name: str
    health: ComponentHealth
    last_update: datetime
    metrics: dict[str, MetricValue]
    alerts: list[PerformanceAlert]
    uptime: float
    error_count: int = 0
    warning_count: int = 0


@dataclass
class MonitoringMetrics:
    """监控指标"""

    # 缓存指标
    cache_hit_rate: float = 0.0
    cache_miss_rate: float = 0.0
    cache_size: int = 0
    cache_evictions: int = 0

    # 优化指标
    optimization_count: int = 0
    optimization_success_rate: float = 0.0
    average_optimization_time: float = 0.0

    # 刷新指标
    refresh_count: int = 0
    refresh_success_rate: float = 0.0
    average_refresh_time: float = 0.0

    # 系统指标
    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    io_usage: float = 0.0

    # 响应时间指标
    average_response_time: float = 0.0
    p95_response_time: float = 0.0
    p99_response_time: float = 0.0


@dataclass
class MonitoringConfig:
    """监控配置"""

    collection_interval: float = 5.0  # 收集间隔（秒）
    retention_period: int = 3600  # 数据保留时间（秒）
    alert_thresholds: dict[str, float] = field(default_factory=dict)
    enabled_metrics: list[str] = field(default_factory=list)
    alert_cooldown: float = 300.0  # 告警冷却时间（秒）


class PerformanceMonitor:
    """性能监控器"""

    def __init__(self, config: MonitoringConfig | None = None) -> None:
        self.config = config or MonitoringConfig()
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 组件注册
        self.components: dict[str, object] = {}
        self.component_status: dict[str, ComponentStatus] = {}
        self.components_lock = threading.RLock()

        # 指标存储
        self.metrics_history: dict[str, deque[MetricValue]] = defaultdict(
            lambda: deque(maxlen=1000),
        )
        self.current_metrics: dict[str, MetricValue] = {}
        self.metrics_lock = threading.Lock()

        # 告警管理
        self.active_alerts: dict[str, PerformanceAlert] = {}
        self.alert_history: deque[PerformanceAlert] = deque(maxlen=1000)
        self.alert_callbacks: list[Callable[[PerformanceAlert], None]] = []
        self.alerts_lock = threading.Lock()

        # 监控状态
        self.is_monitoring = False
        self.monitor_thread: threading.Thread | None = None
        self.start_time = datetime.now()

        # 默认阈值
        self._initialize_default_thresholds()

        self.logger.info("性能监控器已初始化")

    def register_component(self, name: str, component: object) -> bool:
        """注册组件"""
        try:
            with self.components_lock:
                self.components[name] = component
                self.component_status[name] = ComponentStatus(
                    component_name=name,
                    health=ComponentHealth.UNKNOWN,
                    last_update=datetime.now(),
                    metrics={},
                    alerts=[],
                    uptime=0.0,
                )

            self.logger.info("组件已注册: %s", name)
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("注册组件失败: %s, 错误: %s", name, e)
            return False

    def unregister_component(self, name: str) -> bool:
        """注销组件"""
        try:
            with self.components_lock:
                if name in self.components:
                    del self.components[name]
                    del self.component_status[name]
                    self.logger.info("组件已注销: %s", name)
                    return True
                self.logger.warning("组件不存在: %s", name)
                return False

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("注销组件失败: %s, 错误: %s", name, e)
            return False

    def start_monitoring(self) -> bool:
        """启动监控"""
        if self.is_monitoring:
            self.logger.warning("监控已在运行")
            return True

        self.is_monitoring = True
        self.monitor_thread = threading.Thread(target=self._monitoring_loop, daemon=True)
        self.monitor_thread.start()

        self.logger.info("性能监控已启动")
        return True

    def stop_monitoring(self) -> None:
        """停止监控"""
        if not self.is_monitoring:
            return

        self.is_monitoring = False

        if self.monitor_thread:
            self.monitor_thread.join(timeout=5.0)

        self.logger.info("性能监控已停止")

    def collect_metric(
        self, name: str, value: float, metric_type: MetricType, tags: dict[str, str] | None = None
    ) -> None:
        """收集指标"""
        metric = MetricValue(
            name=name,
            value=value,
            metric_type=metric_type,
            tags=tags or {},
        )

        with self.metrics_lock:
            self.current_metrics[name] = metric
            self.metrics_history[name].append(metric)

        # 检查告警阈值
        self._check_alert_threshold(metric)

    def get_current_metrics(self) -> MonitoringMetrics:
        """获取当前指标"""
        metrics = MonitoringMetrics()

        with self.metrics_lock:
            # 缓存指标
            if "cache_hit_rate" in self.current_metrics:
                metrics.cache_hit_rate = self.current_metrics["cache_hit_rate"].value
            if "cache_miss_rate" in self.current_metrics:
                metrics.cache_miss_rate = self.current_metrics["cache_miss_rate"].value
            if "cache_size" in self.current_metrics:
                metrics.cache_size = int(self.current_metrics["cache_size"].value)
            if "cache_evictions" in self.current_metrics:
                metrics.cache_evictions = int(self.current_metrics["cache_evictions"].value)

            # 优化指标
            if "optimization_count" in self.current_metrics:
                metrics.optimization_count = int(
                    self.current_metrics["optimization_count"].value,
                )
            if "optimization_success_rate" in self.current_metrics:
                metrics.optimization_success_rate = self.current_metrics[
                    "optimization_success_rate"
                ].value
            if "average_optimization_time" in self.current_metrics:
                metrics.average_optimization_time = self.current_metrics[
                    "average_optimization_time"
                ].value

            # 刷新指标
            if "refresh_count" in self.current_metrics:
                metrics.refresh_count = int(self.current_metrics["refresh_count"].value)
            if "refresh_success_rate" in self.current_metrics:
                metrics.refresh_success_rate = self.current_metrics["refresh_success_rate"].value
            if "average_refresh_time" in self.current_metrics:
                metrics.average_refresh_time = self.current_metrics["average_refresh_time"].value

            # 系统指标
            if "cpu_usage" in self.current_metrics:
                metrics.cpu_usage = self.current_metrics["cpu_usage"].value
            if "memory_usage" in self.current_metrics:
                metrics.memory_usage = self.current_metrics["memory_usage"].value
            if "io_usage" in self.current_metrics:
                metrics.io_usage = self.current_metrics["io_usage"].value

            # 响应时间指标
            if "average_response_time" in self.current_metrics:
                metrics.average_response_time = self.current_metrics["average_response_time"].value
            if "p95_response_time" in self.current_metrics:
                metrics.p95_response_time = self.current_metrics["p95_response_time"].value
            if "p99_response_time" in self.current_metrics:
                metrics.p99_response_time = self.current_metrics["p99_response_time"].value

        return metrics

    def get_component_status(self, component_name: str | None = None) -> dict[str, ComponentStatus]:
        """获取组件状态"""
        with self.components_lock:
            if component_name:
                status = self.component_status.get(component_name)
                return {component_name: status} if status else {}
            return self.component_status.copy()

    def get_active_alerts(self) -> list[PerformanceAlert]:
        """获取活跃告警"""
        with self.alerts_lock:
            return list(self.active_alerts.values())

    def get_alert_history(self, limit: int = 100) -> list[PerformanceAlert]:
        """获取告警历史"""
        with self.alerts_lock:
            return list(self.alert_history)[-limit:]

    def add_alert_callback(self, callback: Callable[[PerformanceAlert], None]) -> None:
        """添加告警回调"""
        self.alert_callbacks.append(callback)

    def remove_alert_callback(self, callback: Callable[[PerformanceAlert], None]) -> None:
        """移除告警回调"""
        if callback in self.alert_callbacks:
            self.alert_callbacks.remove(callback)

    def set_alert_threshold(self, metric_name: str, threshold: float) -> None:
        """设置告警阈值"""
        self.config.alert_thresholds[metric_name] = threshold
        self.logger.info("告警阈值已设置: %s = %s", metric_name, threshold)

    def resolve_alert(self, alert_id: str) -> bool:
        """解决告警"""
        with self.alerts_lock:
            if alert_id in self.active_alerts:
                alert = self.active_alerts[alert_id]
                alert.is_resolved = True
                alert.resolved_at = datetime.now()

                # 移动到历史记录
                self.alert_history.append(alert)
                del self.active_alerts[alert_id]

                self.logger.info("告警已解决: %s", alert_id)
                return True
            self.logger.warning("告警不存在: %s", alert_id)
            return False

    def get_monitoring_summary(self) -> dict[str, object]:
        """获取监控摘要"""
        current_time = datetime.now()
        uptime = (current_time - self.start_time).total_seconds()

        with self.components_lock:
            component_count = len(self.components)
            healthy_count = sum(
                1
                for status in self.component_status.values()
                if status.health == ComponentHealth.HEALTHY
            )

        with self.alerts_lock:
            active_alert_count = len(self.active_alerts)
            critical_alert_count = sum(
                1 for alert in self.active_alerts.values() if alert.level == AlertLevel.CRITICAL
            )

        with self.metrics_lock:
            metric_count = len(self.current_metrics)

        return {
            "uptime": uptime,
            "is_monitoring": self.is_monitoring,
            "component_count": component_count,
            "healthy_component_count": healthy_count,
            "metric_count": metric_count,
            "active_alert_count": active_alert_count,
            "critical_alert_count": critical_alert_count,
            "collection_interval": self.config.collection_interval,
            "retention_period": self.config.retention_period,
        }

    def _monitoring_loop(self) -> None:
        """监控循环"""
        while self.is_monitoring:
            try:
                self._collect_component_metrics()
                self._update_component_health()
                self._cleanup_old_data()
                time.sleep(self.config.collection_interval)

            except PERFORMANCE_MONITOR_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("监控循环错误: %s", e)
                time.sleep(1.0)

    def _collect_component_metrics(self) -> None:
        """收集组件指标"""
        with self.components_lock:
            for name, component in self.components.items():
                try:
                    # 收集缓存管理器指标
                    if isinstance(component, ICacheManager):
                        self._collect_cache_metrics(name, component)

                    # 收集优化器指标
                    elif isinstance(component, IOptimizer):
                        self._collect_optimization_metrics(name, component)

                    # 收集刷新管理器指标
                    elif hasattr(component, "get_stats"):
                        self._collect_refresh_metrics(name, component)

                except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                    self.logger.error("收集组件指标失败: %s, 错误: %s", name, e)

    def _collect_cache_metrics(self, component_name: str, component: object) -> None:
        """收集缓存指标"""
        try:
            # 检查组件是否实现了缓存管理器接口
            if isinstance(component, ICacheManager):
                # 使用hasattr检查方法是否存在，避免类型检查错误
                if hasattr(component, "get_cache_info"):
                    cache_info = component.get_cache_info()
                    self.collect_metric(
                        f"{component_name}.cache.size", len(cache_info), MetricType.GAUGE
                    )

                if hasattr(component, "get_hit_rate"):
                    hit_rate = component.get_hit_rate()
                    self.collect_metric(
                        f"{component_name}.cache.hit_rate", hit_rate, MetricType.GAUGE
                    )
            else:
                self.logger.debug("组件 %s 不是缓存管理器", component_name)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("收集缓存指标失败 %s: %s", component_name, e)

    def _collect_optimization_metrics(self, component_name: str, component: object) -> None:
        """收集优化指标"""
        try:
            # 检查组件是否实现了优化器接口
            if isinstance(component, IOptimizer):
                # 使用hasattr检查方法是否存在，避免类型检查错误
                if hasattr(component, "get_stats"):
                    stats = component.get_stats()
                    self.logger.debug("优化器统计: %s", stats)
            else:
                self.logger.debug("组件 %s 不是优化器", component_name)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("收集优化指标失败 %s: %s", component_name, e)

    def _collect_refresh_metrics(self, name: str, refresh_manager: object) -> None:
        """收集刷新管理器指标"""
        try:
            # 假设刷新管理器有获取统计信息的方法
            if hasattr(refresh_manager, "get_stats"):
                stats = refresh_manager.get_stats()

                if "refresh_count" in stats:
                    self.collect_metric(
                        f"{name}_refresh_count",
                        stats["refresh_count"],
                        MetricType.COUNTER,
                    )
                if "success_rate" in stats:
                    self.collect_metric(
                        f"{name}_success_rate",
                        stats["success_rate"],
                        MetricType.GAUGE,
                    )
                if "average_time" in stats:
                    self.collect_metric(
                        f"{name}_average_time",
                        stats["average_time"],
                        MetricType.GAUGE,
                    )

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.debug("收集刷新管理器指标失败: %s, 错误: %s", name, e)

    def _update_component_health(self) -> None:
        """更新组件健康状态"""
        current_time = datetime.now()

        with self.components_lock:
            for name, status in self.component_status.items():
                try:
                    # 基于指标和告警判断健康状态
                    health = self._calculate_component_health(name, status)
                    status.health = health
                    status.last_update = current_time
                    status.uptime = (current_time - self.start_time).total_seconds()

                except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                    self.logger.error("更新组件健康状态失败: %s, 错误: %s", name, e)
                    status.health = ComponentHealth.UNKNOWN

    def _calculate_component_health(self, name: str, status: ComponentStatus) -> ComponentHealth:
        """计算组件健康状态"""
        # 检查是否有关键告警
        critical_alerts = [
            alert
            for alert in status.alerts
            if alert.level == AlertLevel.CRITICAL and not alert.is_resolved
        ]

        if critical_alerts:
            return ComponentHealth.UNHEALTHY

        # 检查是否有错误告警
        error_alerts = [
            alert
            for alert in status.alerts
            if alert.level == AlertLevel.ERROR and not alert.is_resolved
        ]

        if error_alerts:
            return ComponentHealth.DEGRADED

        # 检查是否有警告告警
        warning_alerts = [
            alert
            for alert in status.alerts
            if alert.level == AlertLevel.WARNING and not alert.is_resolved
        ]

        if warning_alerts:
            return ComponentHealth.DEGRADED

        return ComponentHealth.HEALTHY

    def _check_alert_threshold(self, metric: MetricValue):
        """检查告警阈值"""
        threshold = self.config.alert_thresholds.get(metric.name)
        if threshold is None:
            return

        # 检查是否超过阈值
        if metric.value > threshold:
            alert_id = f"{metric.name}_{int(time.time())}"

            # 检查冷却时间
            with self.alerts_lock:
                # 查找相同指标的最近告警
                recent_alerts = [
                    alert
                    for alert in self.alert_history
                    if (
                        alert.metric_name == metric.name
                        and (datetime.now() - alert.timestamp).total_seconds()
                        < self.config.alert_cooldown
                    )
                ]

                if recent_alerts:
                    return  # 在冷却时间内，不产生新告警
                # 创建新告警
                alert = PerformanceAlert(
                    alert_id=alert_id,
                    component="monitor",
                    metric_name=metric.name,
                    level=self._get_alert_level(metric.value, threshold),
                    message=f"指标 {metric.name} 超过阈值 {metric.value} > {threshold}",
                    current_value=metric.value,
                    threshold=threshold,
                )

                self.active_alerts[alert_id] = alert

                # 调用告警回调
                for callback in self.alert_callbacks:
                    try:
                        callback(alert)
                    except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                        self.logger.error("告警回调执行失败: %s", e)

                self.logger.warning("产生告警: %s", alert.message)

    def _get_alert_level(self, value: float, threshold: float) -> AlertLevel:
        """获取告警级别"""
        ratio = value / threshold

        if ratio >= 2.0:
            return AlertLevel.CRITICAL
        if ratio >= 1.5:
            return AlertLevel.ERROR
        if ratio >= 1.2:
            return AlertLevel.WARNING
        return AlertLevel.INFO

    def _cleanup_old_data(self):
        """清理旧数据"""
        current_time = datetime.now()
        cutoff_time = current_time - timedelta(seconds=self.config.retention_period)

        # 清理指标历史
        with self.metrics_lock:
            for _metric_name, history in self.metrics_history.items():
                while history and history[0].timestamp < cutoff_time:
                    history.popleft()

        # 清理告警历史
        with self.alerts_lock:
            while self.alert_history and self.alert_history[0].timestamp < cutoff_time:
                self.alert_history.popleft()

    def _initialize_default_thresholds(self):
        """初始化默认阈值"""
        default_thresholds = {
            "cpu_usage": 80.0,
            "memory_usage": 85.0,
            "io_usage": 70.0,
            "cache_miss_rate": 50.0,
            "average_response_time": 1000.0,  # 毫秒
            "error_rate": 5.0,
        }

        for metric_name, threshold in default_thresholds.items():
            if metric_name not in self.config.alert_thresholds:
                self.config.alert_thresholds[metric_name] = threshold


class _PerformanceMonitorHolder:
    monitor: PerformanceMonitor | None = None


_PERFORMANCE_MONITOR_HOLDER = _PerformanceMonitorHolder()
_monitor_lock = threading.Lock()


def get_performance_monitor(config: MonitoringConfig | None = None) -> PerformanceMonitor:
    """获取性能监控器单例实例"""
    if _PERFORMANCE_MONITOR_HOLDER.monitor is None:
        with _monitor_lock:
            if _PERFORMANCE_MONITOR_HOLDER.monitor is None:
                _PERFORMANCE_MONITOR_HOLDER.monitor = PerformanceMonitor(config)

    return _PERFORMANCE_MONITOR_HOLDER.monitor

"""Web性能监控器 - 提供完整的性能监控和报告功能

功能特性：
- 多种指标类型支持（计数器、仪表盘、直方图、计时器）
- 灵活的告警机制
- 性能报告生成
- 指标数据导出
- 自定义指标收集器

设计原则：
- 低开销：监控本身不应影响性能
- 实时性：及时发现性能问题
- 可扩展：支持自定义指标和收集器
- 可观测性：提供丰富的性能洞察
"""

import asyncio
import logging
import statistics
import threading
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TypedDict

from ..contracts.i_performance_monitor import (
    AlertLevel,
    IPerformanceMonitor,
    MetricType,
    PerformanceAlert,
    PerformanceMetric,
)

WEB_PERFORMANCE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]


class CollectionStats(TypedDict):
    total_metrics: int
    collection_errors: int
    last_collection_time: datetime | None


@dataclass
class MetricCollector:
    """指标收集器"""

    name: str
    collect_func: Callable[[], JsonDict]
    interval: float = 60.0  # 收集间隔（秒）
    enabled: bool = True


@dataclass
class AlertRule:
    """告警规则"""

    metric_name: str
    threshold: float
    comparison: str  # 'gt', 'lt', 'eq', 'gte', 'lte'
    level: AlertLevel
    message_template: str
    cooldown: float = 300.0  # 告警冷却时间（秒）
    last_triggered: datetime | None = None


class WebPerformanceMonitor(IPerformanceMonitor):
    """Web性能监控器实现

    提供完整的性能监控功能：
    1. 多种指标类型的收集和存储
    2. 灵活的告警机制
    3. 性能报告生成
    4. 指标数据导出
    """

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        self.config: JsonDict = dict(config or {})
        self.logger = logging.getLogger(__name__)

        # 监控状态
        self._monitoring_active = False
        self._lock = threading.RLock()

        # 指标存储
        self._metrics: dict[str, list[PerformanceMetric]] = defaultdict(list)
        self._metric_metadata: dict[str, JsonDict] = {}

        # 告警管理
        self._alert_rules: dict[str, AlertRule] = {}
        self._active_alerts: list[PerformanceAlert] = []
        self._alert_history: deque[PerformanceAlert] = deque(maxlen=1000)

        # 自定义收集器
        self._custom_collectors: dict[str, MetricCollector] = {}

        # 后台任务
        self._background_tasks: list[asyncio.Task[object]] = []
        self._shutdown_event = asyncio.Event()

        # 性能统计
        self._collection_stats: CollectionStats = {
            "total_metrics": 0,
            "collection_errors": 0,
            "last_collection_time": None,
        }

        # 配置参数
        self._max_metrics_per_type = self._int_config_value("max_metrics_per_type", 1000)
        self._collection_interval = self._float_config_value("collection_interval", 30.0)
        self._alert_check_interval = self._float_config_value("alert_check_interval", 10.0)

    def _int_config_value(self, key: str, default: int) -> int:
        value = self.config.get(key)
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return value
        return default

    def _float_config_value(self, key: str, default: float) -> float:
        value = self.config.get(key)
        if isinstance(value, bool):
            return default
        if isinstance(value, int | float):
            return float(value)
        return default

    @staticmethod
    def _metric_float_value(value: object) -> float:
        if isinstance(value, bool):
            raise TypeError("boolean metric values are not supported")
        if isinstance(value, int | float):
            return float(value)
        raise TypeError(f"metric value must be numeric, got {type(value).__name__}")

    async def start_monitoring(self) -> bool:
        """启动性能监控"""
        try:
            with self._lock:
                if self._monitoring_active:
                    return True

                self.logger.info("启动性能监控...")

                # 启动后台任务
                await self._start_background_tasks()

                self._monitoring_active = True
                self.logger.info("性能监控已启动")
                return True

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("启动性能监控失败: %s", e)
            return False

    async def stop_monitoring(self) -> bool:
        """停止性能监控"""
        try:
            with self._lock:
                if not self._monitoring_active:
                    return True

                self.logger.info("停止性能监控...")

                # 停止后台任务
                await self._stop_background_tasks()

                self._monitoring_active = False
                self.logger.info("性能监控已停止")
                return True

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("停止性能监控失败: %s", e)
            return False

    async def _start_background_tasks(self):
        """启动后台任务"""
        # 自定义收集器任务
        if self._custom_collectors:
            collector_task = asyncio.create_task(self._custom_collection_loop())
            self._background_tasks.append(collector_task)

        # 告警检查任务
        alert_task = asyncio.create_task(self._alert_check_loop())
        self._background_tasks.append(alert_task)

        # 数据清理任务
        cleanup_task = asyncio.create_task(self._data_cleanup_loop())
        self._background_tasks.append(cleanup_task)

    async def _stop_background_tasks(self):
        """停止后台任务"""
        self._shutdown_event.set()

        if self._background_tasks:
            await asyncio.gather(*self._background_tasks, return_exceptions=True)
            self._background_tasks.clear()

        self._shutdown_event.clear()

    async def _custom_collection_loop(self):
        """自定义收集器循环"""
        while self._monitoring_active and not self._shutdown_event.is_set():
            try:
                for collector in self._custom_collectors.values():
                    if collector.enabled:
                        await self._run_custom_collector(collector)

                await asyncio.sleep(self._collection_interval)

            except WEB_PERFORMANCE_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("自定义收集器执行失败: %s", e)
                await asyncio.sleep(5)

    async def _run_custom_collector(self, collector: MetricCollector):
        """运行自定义收集器"""
        try:
            # 在线程池中执行收集函数
            loop = asyncio.get_event_loop()
            metrics_data = await loop.run_in_executor(None, collector.collect_func)

            # 记录收集到的指标
            timestamp = datetime.now()
            for metric_name, value in metrics_data.items():
                await self.record_gauge(
                    f"{collector.name}.{metric_name}",
                    self._metric_float_value(value),
                )

            self._collection_stats["last_collection_time"] = timestamp

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("收集器 %s 执行失败: %s", collector.name, e)
            self._collection_stats["collection_errors"] += 1

    async def _alert_check_loop(self):
        """告警检查循环"""
        while self._monitoring_active and not self._shutdown_event.is_set():
            try:
                await self._check_alert_rules()
                await asyncio.sleep(self._alert_check_interval)

            except WEB_PERFORMANCE_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("告警检查失败: %s", e)
                await asyncio.sleep(10)

    async def _check_alert_rules(self):
        """检查告警规则"""
        current_time = datetime.now()

        for rule in self._alert_rules.values():
            try:
                # 检查冷却时间
                if (
                    rule.last_triggered
                    and (current_time - rule.last_triggered).total_seconds() < rule.cooldown
                ):
                    continue

                # 获取最新指标值
                latest_value = await self._get_latest_metric_value(rule.metric_name)
                if latest_value is None:
                    continue

                # 检查告警条件
                if self._evaluate_alert_condition(latest_value, rule):
                    await self._trigger_alert(rule, latest_value, current_time)

            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("检查告警规则 %s 失败: %s", rule.metric_name, e)

    def _evaluate_alert_condition(self, value: float, rule: AlertRule) -> bool:
        """评估告警条件"""
        if rule.comparison == "gt":
            return value > rule.threshold
        if rule.comparison == "lt":
            return value < rule.threshold
        if rule.comparison == "eq":
            return abs(value - rule.threshold) < 1e-6
        if rule.comparison == "gte":
            return value >= rule.threshold
        if rule.comparison == "lte":
            return value <= rule.threshold
        return False

    async def _trigger_alert(self, rule: AlertRule, value: float, timestamp: datetime):
        """触发告警"""
        message = rule.message_template.format(
            metric_name=rule.metric_name,
            value=value,
            threshold=rule.threshold,
        )

        alert = PerformanceAlert(
            metric_name=rule.metric_name,
            level=rule.level,
            message=message,
            value=value,
            threshold=rule.threshold,
            timestamp=timestamp,
        )

        with self._lock:
            self._active_alerts.append(alert)
            self._alert_history.append(alert)
            rule.last_triggered = timestamp

        self.logger.warning("性能告警: %s", message)

    async def _data_cleanup_loop(self):
        """数据清理循环"""
        while self._monitoring_active and not self._shutdown_event.is_set():
            try:
                await self._cleanup_old_metrics()
                await asyncio.sleep(3600)  # 每小时清理一次

            except WEB_PERFORMANCE_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("数据清理失败: %s", e)
                await asyncio.sleep(300)

    async def _cleanup_old_metrics(self):
        """清理过期指标数据"""
        cutoff_time = datetime.now() - timedelta(hours=24)  # 保留24小时数据

        with self._lock:
            for metric_name, metrics in self._metrics.items():
                # 过滤掉过期数据
                self._metrics[metric_name] = [m for m in metrics if m.timestamp > cutoff_time]

                # 限制每种指标的数量
                if len(self._metrics[metric_name]) > self._max_metrics_per_type:
                    self._metrics[metric_name] = self._metrics[metric_name][
                        -self._max_metrics_per_type :
                    ]

    # IPerformanceMonitor 接口实现

    async def record_counter(self, name: str, value: float = 1.0, tags: dict[str, str] | None = None) -> bool:
        """记录计数器指标"""
        return await self._record_metric(name, MetricType.COUNTER, value, tags)

    async def record_gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> bool:
        """记录仪表盘指标"""
        return await self._record_metric(name, MetricType.GAUGE, value, tags)

    async def record_histogram(
        self, name: str, value: float, tags: dict[str, str] | None = None
    ) -> bool:
        """记录直方图指标"""
        return await self._record_metric(name, MetricType.HISTOGRAM, value, tags)

    async def record_timer(
        self, name: str, duration: float, tags: dict[str, str] | None = None
    ) -> bool:
        """记录计时器指标"""
        return await self._record_metric(name, MetricType.TIMER, duration, tags)

    async def _record_metric(
        self, name: str, metric_type: MetricType, value: float, tags: dict[str, str] | None = None
    ) -> bool:
        """记录指标的通用方法"""
        try:
            metric = PerformanceMetric(
                name=name,
                value=value,
                metric_type=metric_type,
                tags=tags or {},
                timestamp=datetime.now(),
                unit="",
            )

            with self._lock:
                self._metrics[name].append(metric)
                self._collection_stats["total_metrics"] += 1

            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("记录指标 %s 失败: %s", name, e)
            return False

    async def set_alert_threshold(
        self,
        metric_name: str,
        threshold: float,
        level: AlertLevel = AlertLevel.WARNING,
        condition: str = "greater_than",
        message_template: str | None = None,
        comparison: str | None = None,
    ) -> bool:
        """设置告警阈值"""
        try:
            if message_template is None:
                message_template = f"指标 {metric_name} 值 {{value}} 超过阈值 {{threshold}}"

            rule = AlertRule(
                metric_name=metric_name,
                threshold=threshold,
                comparison=comparison or condition,
                level=level,
                message_template=message_template,
            )

            with self._lock:
                self._alert_rules[metric_name] = rule

            self.logger.info("设置告警规则: %s %s %s", metric_name, comparison, threshold)
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("设置告警阈值失败: %s", e)
            return False

    async def get_alerts(
        self,
        level: AlertLevel | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[PerformanceAlert]:
        """获取告警列表"""
        with self._lock:
            alerts = [a for a in self._active_alerts if level is None or a.level == level]
            if start_time:
                alerts = [a for a in alerts if a.timestamp is not None and a.timestamp >= start_time]
            if end_time:
                alerts = [a for a in alerts if a.timestamp is not None and a.timestamp <= end_time]
            return alerts

    async def clear_alerts(self, metric_name: str | None = None) -> bool:
        """清除告警"""
        try:
            with self._lock:
                if metric_name is None:
                    self._active_alerts.clear()
                else:
                    self._active_alerts = [
                        alert for alert in self._active_alerts if alert.metric_name != metric_name
                    ]
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("清除告警失败: %s", e)
            return False

    async def get_performance_report(
        self, start_time: datetime | None = None, end_time: datetime | None = None
    ) -> JsonDict:
        """生成性能报告"""
        try:
            if start_time is None:
                start_time = datetime.now() - timedelta(hours=1)
            if end_time is None:
                end_time = datetime.now()

            metrics_summary: dict[str, JsonDict] = {}
            alerts_by_level: dict[str, int] = {}
            alerts_by_metric: dict[str, int] = {}
            report: JsonDict = {
                "period": {
                    "start": start_time.isoformat(),
                    "end": end_time.isoformat(),
                },
                "metrics_summary": metrics_summary,
                "alerts_summary": {
                    "total_alerts": 0,
                    "by_level": alerts_by_level,
                    "by_metric": alerts_by_metric,
                },
                "collection_stats": dict(self._collection_stats),
            }

            # 生成指标摘要
            with self._lock:
                for _metric_name, metrics in self._metrics.items():
                    # 过滤时间范围内的指标
                    period_metrics = [m for m in metrics if start_time <= m.timestamp <= end_time]

                    if period_metrics:
                        values = [m.value for m in period_metrics]
                        metrics_summary[_metric_name] = {
                            "count": len(values),
                            "min": min(values),
                            "max": max(values),
                            "avg": statistics.mean(values),
                            "median": statistics.median(values),
                        }

                # 生成告警摘要
                period_alerts = [
                    alert
                    for alert in self._alert_history
                    if alert.timestamp is not None and start_time <= alert.timestamp <= end_time
                ]

                report["alerts_summary"] = {
                    "total_alerts": len(period_alerts),
                    "by_level": alerts_by_level,
                    "by_metric": alerts_by_metric,
                }

                for alert in period_alerts:
                    # 按级别统计
                    level_key = alert.level.value
                    alerts_by_level[level_key] = alerts_by_level.get(level_key, 0) + 1

                    # 按指标统计
                    metric_key = alert.metric_name
                    alerts_by_metric[metric_key] = alerts_by_metric.get(metric_key, 0) + 1

            return report

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("生成性能报告失败: %s", e)
            return {}

    async def export_metrics(
        self,
        format_type: str = "json",
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> str | None:
        """导出指标数据"""
        try:
            if start_time is None:
                start_time = datetime.now() - timedelta(hours=1)
            if end_time is None:
                end_time = datetime.now()

            export_data = []

            with self._lock:
                for _metric_name, metrics in self._metrics.items():
                    for metric in metrics:
                        if start_time <= metric.timestamp <= end_time:
                            export_data.append(
                                {
                                    "name": metric.name,
                                    "type": metric.metric_type.value,
                                    "value": metric.value,
                                    "tags": metric.tags,
                                    "timestamp": metric.timestamp.isoformat(),
                                }
                            )

            if format_type.lower() == "json":
                import json

                return json.dumps(export_data, indent=2, ensure_ascii=False)
            if format_type.lower() == "csv":
                # 简化的CSV导出
                lines = ["name,type,value,timestamp"]
                for item in export_data:
                    lines.append(
                        f"{item['name']},{item['type']},{item['value']},{item['timestamp']}"
                    )
                return "\n".join(lines)
            self.logger.error("不支持的导出格式: %s", format_type)
            return None

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("导出指标数据失败: %s", e)
            return None

    async def register_custom_collector(
        self, name: str, collect_func: Callable[[], JsonDict], interval: float | None = 60.0
    ) -> bool:
        """注册自定义指标收集器"""
        try:
            collector = MetricCollector(
                name=name,
                collect_func=collect_func,
                interval=interval or 60.0,
            )

            with self._lock:
                self._custom_collectors[name] = collector

            self.logger.info("注册自定义收集器: %s", name)
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("注册自定义收集器失败: %s", e)
            return False

    async def unregister_custom_collector(self, name: str) -> bool:
        """注销自定义指标收集器"""
        try:
            with self._lock:
                if name in self._custom_collectors:
                    del self._custom_collectors[name]
                    self.logger.info("注销自定义收集器: %s", name)
                    return True
                self.logger.warning("收集器 %s 不存在", name)
                return False

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("注销自定义收集器失败: %s", e)
            return False

    async def _get_latest_metric_value(self, metric_name: str) -> float | None:
        """获取指标的最新值"""
        with self._lock:
            if self._metrics.get(metric_name):
                return self._metrics[metric_name][-1].value
            return None

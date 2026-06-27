"""缓存监控器
负责监控缓存性能、收集统计信息和生成报告
"""

import json
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from zinfra.logging import get_logger


class MetricType(Enum):
    """指标类型"""

    COUNTER = "counter"  # 计数器
    GAUGE = "gauge"  # 仪表盘
    HISTOGRAM = "histogram"  # 直方图
    TIMER = "timer"  # 计时器


@dataclass
class CacheMetric:
    """缓存指标"""

    name: str
    type: MetricType
    value: Any
    timestamp: float = field(default_factory=time.time)
    tags: dict[str, str] = field(default_factory=dict)
    description: str = ""


@dataclass
class CacheStats:
    """缓存统计信息"""

    cache_name: str
    hit_count: int = 0
    miss_count: int = 0
    hit_rate: float = 0.0
    total_requests: int = 0

    # 容量统计
    current_size: int = 0
    max_size: int | None = None
    memory_usage: int = 0  # 字节

    # 性能统计
    avg_get_time: float = 0.0
    avg_set_time: float = 0.0
    eviction_count: int = 0

    # 时间统计
    created_at: float = field(default_factory=time.time)
    last_access: float = field(default_factory=time.time)

    def update_hit_rate(self) -> None:
        """更新命中率"""
        self.total_requests = self.hit_count + self.miss_count
        if self.total_requests > 0:
            self.hit_rate = self.hit_count / self.total_requests
        else:
            self.hit_rate = 0.0


@dataclass
class PerformanceSnapshot:
    """性能快照"""

    timestamp: float
    cache_stats: dict[str, CacheStats]
    system_metrics: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "timestamp": self.timestamp,
            "cache_stats": {
                name: {
                    "hit_count": stats.hit_count,
                    "miss_count": stats.miss_count,
                    "hit_rate": stats.hit_rate,
                    "current_size": stats.current_size,
                    "memory_usage": stats.memory_usage,
                    "avg_get_time": stats.avg_get_time,
                    "avg_set_time": stats.avg_set_time,
                    "eviction_count": stats.eviction_count,
                }
                for name, stats in self.cache_stats.items()
            },
            "system_metrics": self.system_metrics,
        }


class MetricCollector:
    """指标收集器"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.logger = get_logger(f"MetricCollector_{name}")
        self._metrics: dict[str, list[CacheMetric]] = defaultdict(list)
        self._lock = threading.RLock()

    def record_metric(self, metric: CacheMetric) -> None:
        """记录指标"""
        with self._lock:
            self._metrics[metric.name].append(metric)

            # 限制历史记录数量
            if len(self._metrics[metric.name]) > 1000:
                self._metrics[metric.name] = self._metrics[metric.name][-500:]

    def get_metrics(self, name: str, limit: int | None = None) -> list[CacheMetric]:
        """获取指标"""
        with self._lock:
            metrics = self._metrics.get(name, [])
            if limit:
                return metrics[-limit:]
            return metrics.copy()

    def get_latest_metric(self, name: str) -> CacheMetric | None:
        """获取最新指标"""
        with self._lock:
            metrics = self._metrics.get(name, [])
            return metrics[-1] if metrics else None

    def clear_metrics(self, name: str | None = None) -> None:
        """清除指标"""
        with self._lock:
            if name:
                self._metrics.pop(name, None)
            else:
                self._metrics.clear()


class CacheMonitor:
    """缓存监控器"""

    def __init__(self) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()

        # 统计信息
        self._cache_stats: dict[str, CacheStats] = {}

        # 指标收集器
        self._metric_collectors: dict[str, MetricCollector] = {}

        # 性能历史
        self._performance_history: deque = deque(maxlen=1000)

        # 监控配置
        self._monitoring_enabled = True
        self._snapshot_interval = 60  # 秒
        self._last_snapshot_time = time.time()

        # 告警配置
        self._alert_thresholds = {
            "low_hit_rate": 0.5,  # 命中率低于50%告警
            "high_memory_usage": 0.8,  # 内存使用率高于80%告警
            "slow_response": 1.0,  # 响应时间超过1秒告警
        }
        self._alerts: list[dict[str, Any]] = []

        # 自定义指标收集器
        self._custom_collectors: dict[str, Callable] = {}

        self.logger.info("缓存监控器初始化完成")

    def register_cache(self, cache_name: str) -> None:
        """注册缓存"""
        with self._lock:
            if cache_name not in self._cache_stats:
                self._cache_stats[cache_name] = CacheStats(cache_name=cache_name)
                self._metric_collectors[cache_name] = MetricCollector(cache_name)
                self.logger.info("注册缓存监控: %s", cache_name)

    def unregister_cache(self, cache_name: str) -> None:
        """注销缓存"""
        with self._lock:
            self._cache_stats.pop(cache_name, None)
            self._metric_collectors.pop(cache_name, None)
            self.logger.info("注销缓存监控: %s", cache_name)

    def record_hit(self, cache_name: str, response_time: float = 0.0) -> None:
        """记录缓存命中"""
        with self._lock:
            if cache_name in self._cache_stats:
                stats = self._cache_stats[cache_name]
                stats.hit_count += 1
                stats.last_access = time.time()
                stats.update_hit_rate()

                # 更新平均响应时间
                if response_time > 0:
                    total_time = stats.avg_get_time * (stats.hit_count - 1) + response_time
                    stats.avg_get_time = total_time / stats.hit_count

                # 记录指标
                self._record_metric(cache_name, "hit", 1, response_time)

                # 检查告警
                self._check_alerts(cache_name, stats)

    def record_miss(self, cache_name: str, response_time: float = 0.0) -> None:
        """记录缓存未命中"""
        with self._lock:
            if cache_name in self._cache_stats:
                stats = self._cache_stats[cache_name]
                stats.miss_count += 1
                stats.last_access = time.time()
                stats.update_hit_rate()

                # 记录指标
                self._record_metric(cache_name, "miss", 1, response_time)

                # 检查告警
                self._check_alerts(cache_name, stats)

    def record_set(self, cache_name: str, response_time: float = 0.0, size: int = 0) -> None:
        """记录缓存设置"""
        with self._lock:
            if cache_name in self._cache_stats:
                stats = self._cache_stats[cache_name]

                # 更新平均设置时间
                if response_time > 0:
                    set_count = stats.hit_count + stats.miss_count  # 近似设置次数
                    if set_count > 0:
                        total_time = stats.avg_set_time * set_count + response_time
                        stats.avg_set_time = total_time / (set_count + 1)
                    else:
                        stats.avg_set_time = response_time

                # 更新大小
                if size > 0:
                    stats.current_size += 1
                    stats.memory_usage += size

                # 记录指标
                self._record_metric(cache_name, "set", 1, response_time, {"size": size})

    def record_eviction(self, cache_name: str, evicted_count: int = 1) -> None:
        """记录缓存驱逐"""
        with self._lock:
            if cache_name in self._cache_stats:
                stats = self._cache_stats[cache_name]
                stats.eviction_count += evicted_count
                stats.current_size = max(0, stats.current_size - evicted_count)

                # 记录指标
                self._record_metric(cache_name, "eviction", evicted_count)

    def update_cache_size(self, cache_name: str, current_size: int, memory_usage: int = 0) -> None:
        """更新缓存大小"""
        with self._lock:
            if cache_name in self._cache_stats:
                stats = self._cache_stats[cache_name]
                stats.current_size = current_size
                if memory_usage > 0:
                    stats.memory_usage = memory_usage

    def get_cache_stats(self, cache_name: str | None = None) -> dict[str, CacheStats]:
        """获取缓存统计"""
        with self._lock:
            if cache_name:
                stats = self._cache_stats.get(cache_name)
                return {cache_name: stats} if stats else {}
            return self._cache_stats.copy()

    def get_performance_snapshot(self) -> PerformanceSnapshot:
        """获取性能快照"""
        with self._lock:
            system_metrics = self._collect_system_metrics()
            return PerformanceSnapshot(
                timestamp=time.time(),
                cache_stats=self._cache_stats.copy(),
                system_metrics=system_metrics,
            )

    def get_performance_history(self, limit: int | None = None) -> list[PerformanceSnapshot]:
        """获取性能历史"""
        with self._lock:
            history = list(self._performance_history)
            if limit:
                return history[-limit:]
            return history

    def generate_report(self, format: str = "json") -> str:
        """生成监控报告"""
        snapshot = self.get_performance_snapshot()

        if format.lower() == "json":
            return json.dumps(snapshot.to_dict(), indent=2, ensure_ascii=False)
        if format.lower() == "text":
            return self._generate_text_report(snapshot)
        raise ValueError(f"不支持的报告格式: {format}")

    def set_alert_threshold(self, alert_type: str, threshold: float) -> None:
        """设置告警阈值"""
        with self._lock:
            self._alert_thresholds[alert_type] = threshold
            self.logger.info("设置告警阈值 %s = %s", alert_type, threshold)

    def get_alerts(self, limit: int | None = None) -> list[dict[str, Any]]:
        """获取告警"""
        with self._lock:
            if limit:
                return self._alerts[-limit:]
            return self._alerts.copy()

    def clear_alerts(self) -> None:
        """清除告警"""
        with self._lock:
            self._alerts.clear()

    def register_custom_collector(self, name: str, collector: Callable) -> None:
        """注册自定义指标收集器"""
        with self._lock:
            self._custom_collectors[name] = collector
            self.logger.info("注册自定义指标收集器: %s", name)

    def unregister_custom_collector(self, name: str) -> None:
        """注销自定义指标收集器"""
        with self._lock:
            self._custom_collectors.pop(name, None)
            self.logger.info("注销自定义指标收集器: %s", name)

    def start_monitoring(self) -> None:
        """启动监控"""
        with self._lock:
            self._monitoring_enabled = True
            self.logger.info("启动缓存监控")

    def stop_monitoring(self) -> None:
        """停止监控"""
        with self._lock:
            self._monitoring_enabled = False
            self.logger.info("停止缓存监控")

    def is_monitoring_enabled(self) -> bool:
        """检查监控是否启用"""
        return self._monitoring_enabled

    def take_snapshot(self) -> None:
        """手动创建性能快照"""
        if not self._monitoring_enabled:
            return

        snapshot = self.get_performance_snapshot()
        with self._lock:
            self._performance_history.append(snapshot)
            self._last_snapshot_time = time.time()

    def _record_metric(
        self,
        cache_name: str,
        metric_name: str,
        value: object,
        response_time: float = 0.0,
        tags: dict[str, object] | None = None,
    ) -> None:
        """记录指标"""
        if not self._monitoring_enabled:
            return

        collector = self._metric_collectors.get(cache_name)
        if collector:
            metric_tags = {"cache": cache_name}
            if tags:
                metric_tags.update({k: str(v) for k, v in tags.items()})

            metric = CacheMetric(
                name=metric_name,
                type=MetricType.COUNTER,
                value=value,
                tags=metric_tags,
            )

            if response_time > 0:
                time_metric = CacheMetric(
                    name=f"{metric_name}_time",
                    type=MetricType.TIMER,
                    value=response_time,
                    tags=metric_tags,
                )
                collector.record_metric(time_metric)

            collector.record_metric(metric)

    def _check_alerts(self, cache_name: str, stats: CacheStats) -> None:
        """检查告警条件"""
        if not self._monitoring_enabled:
            return

        current_time = time.time()

        # 检查命中率告警
        if stats.hit_rate < self._alert_thresholds.get("low_hit_rate", 0.5):
            alert = {
                "type": "low_hit_rate",
                "cache_name": cache_name,
                "current_value": stats.hit_rate,
                "threshold": self._alert_thresholds["low_hit_rate"],
                "timestamp": current_time,
                "message": f"缓存 {cache_name} 命中率过低 {stats.hit_rate:.2%}",
            }
            self._alerts.append(alert)

        # 检查响应时间告警
        if stats.avg_get_time > self._alert_thresholds.get("slow_response", 1.0):
            alert = {
                "type": "slow_response",
                "cache_name": cache_name,
                "current_value": stats.avg_get_time,
                "threshold": self._alert_thresholds["slow_response"],
                "timestamp": current_time,
                "message": f"缓存 {cache_name} 响应时间过慢: {stats.avg_get_time:.3f}s",
            }
            self._alerts.append(alert)

        # 限制告警数量
        if len(self._alerts) > 100:
            self._alerts = self._alerts[-50:]

    def _collect_system_metrics(self) -> dict[str, Any]:
        """收集系统指标"""
        metrics = {
            "timestamp": time.time(),
            "total_caches": len(self._cache_stats),
            "monitoring_enabled": self._monitoring_enabled,
        }

        # 运行自定义收集器
        for name, collector in self._custom_collectors.items():
            try:
                custom_metrics = collector()
                if isinstance(custom_metrics, dict):
                    metrics[f"custom_{name}"] = custom_metrics
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning("自定义收集器 %s 执行失败: %s", name, e)

        return metrics

    def _generate_text_report(self, snapshot: PerformanceSnapshot) -> str:
        """生成文本格式报告"""
        lines = [
            "=== 缓存监控报告 ===",
            f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(snapshot.timestamp))}",
            "",
            "缓存统计:",
        ]

        for cache_name, stats in snapshot.cache_stats.items():
            lines.extend(
                [
                    f"  {cache_name}:",
                    f"    命中率: {stats.hit_rate:.2%} ({stats.hit_count}/{stats.total_requests})",
                    f"    当前大小: {stats.current_size}",
                    f"    内存使用: {stats.memory_usage / 1024 / 1024:.2f} MB",
                    f"    平均获取时间: {stats.avg_get_time:.3f}s",
                    f"    平均设置时间: {stats.avg_set_time:.3f}s",
                    f"    驱逐次数: {stats.eviction_count}",
                    "",
                ]
            )

        monitoring_status = "启用" if snapshot.system_metrics.get("monitoring_enabled") else "禁用"
        lines.extend(
            [
                "系统指标:",
                f"  总缓存数: {snapshot.system_metrics.get('total_caches', 0)}",
                f"  监控状态: {monitoring_status}",
            ]
        )

        return "\n".join(lines)


class _CacheMonitorHolder:
    monitor: CacheMonitor | None = None


_CACHE_MONITOR_HOLDER = _CacheMonitorHolder()
_monitor_lock = threading.Lock()


def get_cache_monitor() -> CacheMonitor:
    """获取全局缓存监控器实例（单例模式）"""
    if _CACHE_MONITOR_HOLDER.monitor is None:
        with _monitor_lock:
            if _CACHE_MONITOR_HOLDER.monitor is None:
                _CACHE_MONITOR_HOLDER.monitor = CacheMonitor()

    return _CACHE_MONITOR_HOLDER.monitor

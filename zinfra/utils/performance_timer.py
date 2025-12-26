"""性能计时器工具

提供简单易用的性能监控工具，用于诊断Web应用加载慢的问题。
"""

import logging
import time
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger(__name__)


class PerformanceTimer:
    """性能计时器 - 使用上下文管理器"""

    def __init__(self, operation: str, warn_threshold: float = 1.0, log_level: str = "INFO"):
        """初始化性能计时器

        Args:
            operation: 操作名称
            warn_threshold: 警告阈值（秒），超过此时间将记录WARNING
            log_level: 日志级别 (DEBUG, INFO, WARNING, ERROR)
        """
        self.operation = operation
        self.warn_threshold = warn_threshold
        self.log_level = log_level.upper()
        self.start_time = None
        self.end_time = None
        self.elapsed = None

    def __enter__(self):
        """进入上下文"""
        self.start_time = time.time()
        if self.log_level == "DEBUG":
            logger.debug(f"⏱️ 开始: {self.operation}")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """退出上下文"""
        self.end_time = time.time()
        self.elapsed = self.end_time - self.start_time

        # 根据耗时选择日志级别
        if self.elapsed > self.warn_threshold:
            logger.warning(
                f"⚠️ {self.operation}: {self.elapsed:.3f}秒 (超过阈值 {self.warn_threshold}秒)"
            )
        elif self.log_level == "INFO":
            logger.info(f"⏱️ {self.operation}: {self.elapsed:.3f}秒")
        elif self.log_level == "DEBUG":
            logger.debug(f"⏱️ 完成: {self.operation} - {self.elapsed:.3f}秒")

        return False  # Don't suppress exceptions


@contextmanager
def timer(operation: str, warn_threshold: float = 1.0, log_level: str = "INFO"):
    """性能计时器的简化函数版本

    用法:
        with timer("加载数据"):
            load_data()

    Args:
        operation: 操作名称
        warn_threshold: 警告阈值（秒）
        log_level: 日志级别
    """
    perf_timer = PerformanceTimer(operation, warn_threshold, log_level)
    with perf_timer:
        yield perf_timer


class PerformanceMonitor:
    """性能监控器 - 收集和分析性能数据"""

    def __init__(self):
        """初始化性能监控器"""
        self.metrics: dict[str, list[float]] = {}
        self.logger = logging.getLogger(__name__)

    def record(self, operation: str, elapsed: float):
        """记录操作耗时

        Args:
            operation: 操作名称
            elapsed: 耗时（秒）
        """
        if operation not in self.metrics:
            self.metrics[operation] = []
        self.metrics[operation].append(elapsed)

    def get_stats(self, operation: str) -> dict[str, Any] | None:
        """获取操作的统计信息

        Args:
            operation: 操作名称

        Returns:
            统计信息字典，包含: count, total, avg, min, max
        """
        if operation not in self.metrics or not self.metrics[operation]:
            return None

        times = self.metrics[operation]
        return {
            "count": len(times),
            "total": sum(times),
            "avg": sum(times) / len(times),
            "min": min(times),
            "max": max(times),
        }

    def get_all_stats(self) -> dict[str, dict[str, Any]]:
        """获取所有操作的统计信息

        Returns:
            所有操作的统计信息字典
        """
        result: dict[str, dict[str, Any]] = {}
        for op in self.metrics:
            stats = self.get_stats(op)
            if stats is not None:
                result[op] = stats
        return result

    def print_summary(self):
        """打印性能摘要"""
        self.logger.info("=" * 60)
        self.logger.info("性能监控摘要")
        self.logger.info("=" * 60)

        for operation, stats in self.get_all_stats().items():
            self.logger.info(f"\n操作: {operation}")
            self.logger.info(f"  执行次数: {stats['count']}")
            self.logger.info(f"  总耗时: {stats['total']:.3f}秒")
            self.logger.info(f"  平均耗时: {stats['avg']:.3f}秒")
            self.logger.info(f"  最小耗时: {stats['min']:.3f}秒")
            self.logger.info(f"  最大耗时: {stats['max']:.3f}秒")

        self.logger.info("=" * 60)

    def clear(self):
        """清除所有性能数据"""
        self.metrics.clear()


# 全局性能监控器实例
_global_monitor = PerformanceMonitor()


def get_performance_monitor() -> PerformanceMonitor:
    """获取全局性能监控器实例

    Returns:
        PerformanceMonitor实例
    """
    return _global_monitor


# 导出
__all__ = [
    "PerformanceTimer",
    "timer",
    "PerformanceMonitor",
    "get_performance_monitor",
]

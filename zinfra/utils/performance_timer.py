"""性能计时器工具

提供简单易用的性能监控工具，用于诊断Web应用加载慢的问题。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from types import TracebackType
from typing import Literal, TypedDict

logger = logging.getLogger(__name__)


class PerformanceStats(TypedDict):
    count: int
    total: float
    avg: float
    min: float
    max: float


class PerformanceTimer:
    """性能计时器 - 使用上下文管理器"""

    def __init__(self, operation: str, warn_threshold: float = 1.0, log_level: str = "INFO") -> None:
        """初始化性能计时器

        Args:
            operation: 操作名称
            warn_threshold: 警告阈值（秒），超过此时间将记录WARNING
            log_level: 日志级别 (DEBUG, INFO, WARNING, ERROR)
        """
        self.operation = operation
        self.warn_threshold = warn_threshold
        self.log_level = log_level.upper()
        self.start_time: float | None = None
        self.end_time: float | None = None
        self.elapsed: float | None = None

    def __enter__(self) -> PerformanceTimer:
        """进入上下文"""
        self.start_time = time.time()
        if self.log_level == "DEBUG":
            logger.debug("⏱️ 开始: %s", self.operation)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> Literal[False]:
        """退出上下文"""
        self.end_time = time.time()
        if self.start_time is None:
            # 防御性兜底：理论上 __enter__ 必定已设置 start_time
            self.start_time = self.end_time
        self.elapsed = self.end_time - self.start_time

        elapsed = float(self.elapsed or 0.0)

        # 根据耗时选择日志级别
        if elapsed > self.warn_threshold:
            logger.warning(
                "⚠️ %s: %.3f秒 (超过阈值 %s秒)",
                self.operation,
                elapsed,
                self.warn_threshold,
            )
        elif self.log_level == "INFO":
            logger.info("⏱️ %s: %.3f秒", self.operation, elapsed)
        elif self.log_level == "DEBUG":
            logger.debug("⏱️ 完成: %s - %.3f秒", self.operation, elapsed)

        return False  # Don't suppress exceptions


@contextmanager
def timer(operation: str, warn_threshold: float = 1.0, log_level: str = "INFO") -> Iterator[PerformanceTimer]:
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

    def __init__(self) -> None:
        """初始化性能监控器"""
        self.metrics: dict[str, list[float]] = {}
        self.logger = logging.getLogger(__name__)

    def record(self, operation: str, elapsed: float) -> None:
        """记录操作耗时

        Args:
            operation: 操作名称
            elapsed: 耗时（秒）
        """
        if operation not in self.metrics:
            self.metrics[operation] = []
        self.metrics[operation].append(elapsed)

    def get_stats(self, operation: str) -> PerformanceStats | None:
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

    def get_all_stats(self) -> dict[str, PerformanceStats]:
        """获取所有操作的统计信息

        Returns:
            所有操作的统计信息字典
        """
        stats: dict[str, PerformanceStats] = {}
        for operation in self.metrics:
            operation_stats = self.get_stats(operation)
            if operation_stats is not None:
                stats[operation] = operation_stats
        return stats

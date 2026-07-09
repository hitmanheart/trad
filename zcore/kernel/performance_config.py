"""测试性能优化配置模块
优化容器启动时间、数据库连接超时，减少测试执行时间
"""

import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from functools import wraps
from typing import ParamSpec, Protocol, TypedDict, TypeVar

from zinfra.web_performance.unified_performance_engine.performance_monitor import MetricType

# 导入统一性能引擎组件
from zinfra.web_performance.unified_performance_engine.unified_performance_engine import (
    get_unified_performance_engine,
)

logger = logging.getLogger(__name__)
P = ParamSpec("P")
R = TypeVar("R")


class SlowTestRecord(TypedDict):
    test_name: str
    duration_seconds: float
    timestamp: float


class PerformanceMetricSummary(TypedDict):
    count: int
    avg_seconds: float
    min_seconds: float
    max_seconds: float
    total_seconds: float


class PerformanceSummary(TypedDict, total=False):
    total_metrics: int
    slow_tests_count: int
    metrics_summary: dict[str, PerformanceMetricSummary]
    slow_tests: list[SlowTestRecord]


class _ContainerManagerLike(Protocol):
    def set_resource_limits(self, resource_limits: dict[str, str]) -> None: ...

    def set_timeouts(
        self,
        *,
        startup_timeout: int,
        health_check_interval: int,
        max_retries: int,
    ) -> None: ...

    def enable_container_reuse(self, enabled: bool) -> None: ...


class _DatabaseManagerLike(Protocol):
    def configure_connections(
        self,
        *,
        timeout: int,
        max_connections: int,
        pool_size: int,
        retry_attempts: int,
        retry_delay: float,
    ) -> None: ...

    def enable_connection_pooling(self, enabled: bool) -> None: ...

    def set_reset_strategy(self, reset_strategy: str) -> None: ...


class OptimizationLevel(Enum):
    """优化级别"""

    MINIMAL = "minimal"  # 最小优化，保持稳定性
    BALANCED = "balanced"  # 平衡性能和稳定性
    AGGRESSIVE = "aggressive"  # 激进优化，最大性能


@dataclass
class ContainerConfig:
    """容器配置"""

    startup_timeout_seconds: int = 30
    health_check_interval_seconds: int = 2
    max_health_check_retries: int = 15
    container_reuse_enabled: bool = True
    parallel_startup_enabled: bool = False  # 保持False避免并发问题
    resource_limits: dict[str, str] = field(
        default_factory=lambda: {"memory": "512m", "cpus": "1.0"},
    )


@dataclass
class DatabaseConfig:
    """数据库配置"""

    connection_timeout_seconds: int = 10
    query_timeout_seconds: int = 30
    max_connections: int = 10
    connection_pool_size: int = 5
    connection_retry_attempts: int = 3
    connection_retry_delay_seconds: float = 1.0
    enable_connection_pooling: bool = True
    reset_strategy: str = "truncate"  # truncate, drop_recreate, selective


@dataclass
class TestPerformanceConfig:
    """测试性能配置"""

    optimization_level: OptimizationLevel = OptimizationLevel.BALANCED
    container_config: ContainerConfig = field(default_factory=ContainerConfig)
    database_config: DatabaseConfig = field(default_factory=DatabaseConfig)

    # 测试执行配置
    enable_test_parallelization: bool = False  # 保持False
    test_timeout_seconds: int = 300
    setup_timeout_seconds: int = 60
    teardown_timeout_seconds: int = 30

    # 缓存配置
    enable_fixture_caching: bool = True
    enable_container_reuse: bool = True
    cache_cleanup_interval_minutes: int = 30

    # 监控配置
    enable_performance_monitoring: bool = True
    log_slow_tests_threshold_seconds: float = 5.0
    collect_memory_metrics: bool = False  # 避免额外开销

    @classmethod
    def from_environment(cls) -> "TestPerformanceConfig":
        """从环境变量创建配置"""
        optimization_level = OptimizationLevel(os.getenv("TEST_OPTIMIZATION_LEVEL", "balanced"))

        container_config = ContainerConfig(
            startup_timeout_seconds=int(os.getenv("CONTAINER_STARTUP_TIMEOUT", "30")),
            health_check_interval_seconds=int(os.getenv("HEALTH_CHECK_INTERVAL", "2")),
            max_health_check_retries=int(os.getenv("MAX_HEALTH_CHECK_RETRIES", "15")),
            container_reuse_enabled=os.getenv("CONTAINER_REUSE_ENABLED", "true").lower() == "true",
            parallel_startup_enabled=False,  # 强制禁用
        )

        database_config = DatabaseConfig(
            connection_timeout_seconds=int(os.getenv("DB_CONNECTION_TIMEOUT", "10")),
            query_timeout_seconds=int(os.getenv("DB_QUERY_TIMEOUT", "30")),
            max_connections=int(os.getenv("DB_MAX_CONNECTIONS", "10")),
            connection_pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
            connection_retry_attempts=int(os.getenv("DB_RETRY_ATTEMPTS", "3")),
            enable_connection_pooling=os.getenv("DB_ENABLE_POOLING", "true").lower() == "true",
            reset_strategy=os.getenv("DB_RESET_STRATEGY", "truncate"),
        )

        return cls(
            optimization_level=optimization_level,
            container_config=container_config,
            database_config=database_config,
            enable_test_parallelization=False,  # 强制禁用
            test_timeout_seconds=int(os.getenv("TEST_TIMEOUT", "300")),
            enable_fixture_caching=os.getenv("ENABLE_FIXTURE_CACHING", "true").lower() == "true",
            enable_container_reuse=os.getenv("ENABLE_CONTAINER_REUSE", "true").lower() == "true",
            enable_performance_monitoring=(
                os.getenv("ENABLE_PERF_MONITORING", "true").lower() == "true"
            ),
        )

    def apply_optimization_level(self) -> None:
        """根据优化级别调整配置"""
        if self.optimization_level == OptimizationLevel.MINIMAL:
            # 最小优化：保守设置
            self.container_config.startup_timeout_seconds = 45
            self.container_config.health_check_interval_seconds = 3
            self.database_config.connection_timeout_seconds = 15
            self.database_config.connection_retry_attempts = 5
            self.enable_fixture_caching = False

        elif self.optimization_level == OptimizationLevel.BALANCED:
            # 平衡优化：默认设置
            pass

        elif self.optimization_level == OptimizationLevel.AGGRESSIVE:
            # 激进优化：快速设置
            self.container_config.startup_timeout_seconds = 20
            self.container_config.health_check_interval_seconds = 1
            self.container_config.max_health_check_retries = 10
            self.database_config.connection_timeout_seconds = 5
            self.database_config.query_timeout_seconds = 15
            self.database_config.connection_retry_delay_seconds = 0.5
            self.test_timeout_seconds = 180
            self.setup_timeout_seconds = 30


class PerformanceMonitor:
    """性能监控器"""

    def __init__(self, config: TestPerformanceConfig) -> None:
        self.config = config
        self.metrics: dict[str, list[float]] = {}
        self.slow_tests: list[SlowTestRecord] = []
        self._lock = threading.Lock()

    def record_test_duration(self, test_name: str, duration_seconds: float) -> None:
        """记录测试执行时间"""
        if not self.config.enable_performance_monitoring:
            return

        with self._lock:
            if test_name not in self.metrics:
                self.metrics[test_name] = []
            self.metrics[test_name].append(duration_seconds)

            # 记录慢测试
            if duration_seconds > self.config.log_slow_tests_threshold_seconds:
                self.slow_tests.append(
                    {
                        "test_name": test_name,
                        "duration_seconds": duration_seconds,
                        "timestamp": time.time(),
                    },
                )
                logger.warning("慢测试检测: %s 耗时 %.2fs", test_name, duration_seconds)

    def record_container_startup(self, container_name: str, startup_time_seconds: float) -> None:
        """记录容器启动时间"""
        if not self.config.enable_performance_monitoring:
            return

        metric_name = f"container_startup_{container_name}"
        with self._lock:
            if metric_name not in self.metrics:
                self.metrics[metric_name] = []
            self.metrics[metric_name].append(startup_time_seconds)

        logger.info("容器启动: %s 耗时 %.2fs", container_name, startup_time_seconds)

    def record_database_operation(self, operation: str, duration_seconds: float) -> None:
        """记录数据库操作时间"""
        if not self.config.enable_performance_monitoring:
            return

        metric_name = f"db_operation_{operation}"
        with self._lock:
            if metric_name not in self.metrics:
                self.metrics[metric_name] = []
            self.metrics[metric_name].append(duration_seconds)

    def get_performance_summary(self) -> PerformanceSummary:
        """获取性能摘要"""
        with self._lock:
            metrics_summary: dict[str, PerformanceMetricSummary] = {}
            summary: PerformanceSummary = {
                "total_metrics": len(self.metrics),
                "slow_tests_count": len(self.slow_tests),
                "metrics_summary": metrics_summary,
            }

            for metric_name, values in self.metrics.items():
                if values:
                    metrics_summary[metric_name] = {
                        "count": len(values),
                        "avg_seconds": sum(values) / len(values),
                        "min_seconds": min(values),
                        "max_seconds": max(values),
                        "total_seconds": sum(values),
                    }

            if self.slow_tests:
                summary["slow_tests"] = self.slow_tests[-10:]  # 最近10个慢测试

            return summary

    def reset_metrics(self) -> None:
        """重置指标"""
        with self._lock:
            self.metrics.clear()
            self.slow_tests.clear()


class ContainerOptimizer:
    """容器优化器"""

    def __init__(self, config: TestPerformanceConfig) -> None:
        self.config = config
        self.monitor = PerformanceMonitor(config)
        self._container_cache: dict[str, object] = {}
        self._cache_lock = threading.Lock()

    def optimize_container_startup(self, container_manager: _ContainerManagerLike) -> None:
        """优化容器启动"""
        # 应用资源限制
        if hasattr(container_manager, "set_resource_limits"):
            container_manager.set_resource_limits(self.config.container_config.resource_limits)

        # 应用超时配置
        if hasattr(container_manager, "set_timeouts"):
            container_manager.set_timeouts(
                startup_timeout=self.config.container_config.startup_timeout_seconds,
                health_check_interval=self.config.container_config.health_check_interval_seconds,
                max_retries=self.config.container_config.max_health_check_retries,
            )

        # 启用容器复用
        if self.config.container_config.container_reuse_enabled and hasattr(
            container_manager,
            "enable_container_reuse",
        ):
            container_manager.enable_container_reuse(True)

    def optimize_database_connections(self, db_manager: _DatabaseManagerLike) -> None:
        """优化数据库连接"""
        # 应用连接配置
        if hasattr(db_manager, "configure_connections"):
            db_manager.configure_connections(
                timeout=self.config.database_config.connection_timeout_seconds,
                max_connections=self.config.database_config.max_connections,
                pool_size=self.config.database_config.connection_pool_size,
                retry_attempts=self.config.database_config.connection_retry_attempts,
                retry_delay=self.config.database_config.connection_retry_delay_seconds,
            )

        # 启用连接池
        if self.config.database_config.enable_connection_pooling and hasattr(
            db_manager,
            "enable_connection_pooling",
        ):
            db_manager.enable_connection_pooling(True)

        # 设置重置策略
        if hasattr(db_manager, "set_reset_strategy"):
            db_manager.set_reset_strategy(self.config.database_config.reset_strategy)

    def get_cached_container(self, container_key: str) -> object | None:
        """获取缓存的容器"""
        if not self.config.enable_container_reuse:
            return None

        with self._cache_lock:
            return self._container_cache.get(container_key)

    def cache_container(self, container_key: str, container: object) -> None:
        """缓存容器"""
        if not self.config.enable_container_reuse:
            return

        with self._cache_lock:
            self._container_cache[container_key] = container

    def cleanup_cache(self) -> None:
        """清理缓存"""
        with self._cache_lock:
            self._container_cache.clear()


# 装饰器：性能监控（更新为使用统一性能引擎）
def monitor_performance(test_name: str | None = None) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """性能监控装饰器（已更新为使用统一性能引擎）"""

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            name = test_name or func.__name__
            start_time = time.time()
            try:
                result = func(*args, **kwargs)
                return result
            finally:
                duration = time.time() - start_time
                # 使用统一性能引擎记录性能数据
                engine = get_unified_performance_engine()
                monitor = getattr(engine, "monitor", None)
                if monitor is not None:
                    monitor.collect_metric(
                        f"test_duration_{name}",
                        duration,
                        MetricType.TIMER,
                    )

        return wrapper

    return decorator

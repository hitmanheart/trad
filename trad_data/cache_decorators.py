"""缓存操作装饰器模块

为DataCache提供统一的异常处理、性能监控和日志记录装饰器。
采用最小入侵方式重构，保持向后兼容性。
"""

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from typing import Any, ParamSpec, TypeVar, cast

logger = logging.getLogger(__name__)
P = ParamSpec("P")
R = TypeVar("R")
CACHE_OPERATION_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class CacheMetrics:
    """缓存操作指标收集器"""

    def __init__(self) -> None:
        self.hit_count = 0
        self.miss_count = 0
        self.error_count = 0
        self.total_time = 0.0
        self.operation_count = 0

    def record_hit(self, duration: float) -> None:
        """记录缓存命中"""
        self.hit_count += 1
        self.total_time += duration
        self.operation_count += 1

    def record_miss(self, duration: float) -> None:
        """记录缓存未命中"""
        self.miss_count += 1
        self.total_time += duration
        self.operation_count += 1

    def record_error(self, duration: float) -> None:
        """记录缓存错误"""
        self.error_count += 1
        self.total_time += duration
        self.operation_count += 1

    @property
    def hit_rate(self) -> float:
        """计算命中率"""
        total = self.hit_count + self.miss_count
        return self.hit_count / total if total > 0 else 0.0

    @property
    def avg_time(self) -> float:
        """计算平均响应时间"""
        return self.total_time / self.operation_count if self.operation_count > 0 else 0.0


# 全局指标收集器
cache_metrics = CacheMetrics()


def cache_operation_monitor(
    operation_type: str = "unknown",
) -> Callable[[Callable[P, R]], Callable[P, R | None]]:
    """缓存操作监控装饰器

    Args:
        operation_type: 操作类型（get/set/delete等）

    """

    def decorator(func: Callable[P, R]) -> Callable[P, R | None]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R | None:
            start_time = time.time()
            # operation_success = False
            result = None

            try:
                result = func(*args, **kwargs)
                # operation_success = True

                # 判断是否为缓存命中（针对get操作）
                if operation_type == "get" and result is not None:
                    cache_metrics.record_hit(time.time() - start_time)
                elif operation_type == "get" and result is None:
                    cache_metrics.record_miss(time.time() - start_time)
                else:
                    cache_metrics.record_hit(time.time() - start_time)

                return result

            except CACHE_OPERATION_RECOVERABLE_EXCEPTIONS as e:
                duration = time.time() - start_time
                cache_metrics.record_error(duration)

                logger.error(
                    "Cache %s operation failed: %s",
                    operation_type,
                    e,
                    extra={
                        "operation": operation_type,
                        "duration": duration,
                        "args_count": len(args),
                        "kwargs_keys": list(kwargs.keys()),
                    },
                )

                # 对于get操作，异常时返回None而不是抛出异常
                if operation_type == "get":
                    return None
                raise

        return wrapper

    return decorator


def cache_exception_handler(
    fallback_value: Any = None, log_errors: bool = True
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """缓存异常处理装饰器

    Args:
        fallback_value: 异常时的回退值
        log_errors: 是否记录错误日志

    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return func(*args, **kwargs)
            except CACHE_OPERATION_RECOVERABLE_EXCEPTIONS as e:
                if log_errors:
                    logger.warning(
                        "Cache operation %s failed, using fallback: %s",
                        func.__name__,
                        e,
                        extra={"function": func.__name__, "error": str(e)},
                    )
                return cast(R, fallback_value)

        return wrapper

    return decorator


@contextmanager
def cache_operation_context(
    operation_name: str, key: str | None = None
) -> Iterator[None]:
    """缓存操作上下文管理器

    提供统一的日志记录和性能监控上下文。

    Args:
        operation_name: 操作名称
        key: 缓存键（可选）

    """
    start_time = time.time()

    try:
        logger.debug(
            "Starting cache %s",
            operation_name,
            extra={"operation": operation_name, "key": key},
        )
        yield

    except CACHE_OPERATION_RECOVERABLE_EXCEPTIONS as e:
        duration = time.time() - start_time
        logger.error(
            "Cache %s failed after %.3fs: %s",
            operation_name,
            duration,
            e,
            extra={"operation": operation_name, "key": key, "duration": duration, "error": str(e)},
        )
        raise

    else:
        duration = time.time() - start_time
        logger.debug(
            "Cache %s completed in %.3fs",
            operation_name,
            duration,
            extra={"operation": operation_name, "key": key, "duration": duration},
        )


def get_cache_metrics() -> dict[str, int | float]:
    """获取缓存指标统计

    Returns:
        包含缓存指标的字典

    """
    return {
        "hit_count": cache_metrics.hit_count,
        "miss_count": cache_metrics.miss_count,
        "error_count": cache_metrics.error_count,
        "hit_rate": cache_metrics.hit_rate,
        "avg_time": cache_metrics.avg_time,
        "total_operations": cache_metrics.operation_count,
    }


def reset_cache_metrics() -> None:
    """重置缓存指标"""
    global cache_metrics
    cache_metrics = CacheMetrics()

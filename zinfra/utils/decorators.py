"""装饰器工具模块

提供各种装饰器工具函数，包括缓存、重试、日志记录、性能监控等功能。
"""

import functools
import logging
import sys
import time
from collections.abc import Callable
from typing import ParamSpec, TypeVar, cast, overload

from share.exceptions.core_exceptions import TimeoutError as RetryError

_P = ParamSpec("_P")
_R = TypeVar("_R")
_T = TypeVar("_T")

DECORATOR_WRAPPER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class DecoratorUtils:
    """装饰器工具类

    提供各种装饰器功能的实现。
    """

    def __init__(self) -> None:
        self._logger = logging.getLogger(__name__)

    def retry(
        self,
        max_attempts: int = 3,
        delay: float = 1.0,
        backoff: float = 2.0,
        exceptions: type[Exception] | tuple[type[Exception], ...] = Exception,
    ) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
        """重试装饰器

        Args:
            max_attempts: 最大重试次数，默认为3
            delay: 初始延迟时间（秒），默认为1.0
            backoff: 退避因子，默认为2.0
            exceptions: 需要重试的异常类型，默认为所有异常

        Returns:
            Callable: 装饰器函数
        """

        def decorator(func: Callable[_P, _R]) -> Callable[_P, _R]:
            @functools.wraps(func)
            def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
                current_delay = delay

                for attempt in range(1, max_attempts + 1):
                    try:
                        return func(*args, **kwargs)
                    except exceptions as e:
                        if attempt == max_attempts:
                            self._logger.error(
                                "函数 %s 重试 %s 次后失败: %s",
                                func.__name__,
                                max_attempts,
                                e,
                            )
                            raise RetryError(
                                f"函数 {func.__name__} 重试 {max_attempts} 次后失败"
                            ) from e

                        self._logger.warning(
                            "函数 %s 第 %s 次尝试失败，%s 秒后重试: %s",
                            func.__name__,
                            attempt,
                            current_delay,
                            e,
                        )

                        time.sleep(current_delay)
                        current_delay *= backoff

                # 理论上不会执行到这里
                raise RetryError(f"函数 {func.__name__} 重试失败")

            return wrapper

        return decorator

    def cache_result(
        self,
        max_size: int = 1000,
        ttl: float | None = None,
        key_func: Callable[..., str] | None = None,
    ) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
        """缓存结果装饰器

        Args:
            max_size: 最大缓存大小，默认为1000
            ttl: 缓存生存时间（秒），None表示永不过期
            key_func: 缓存键生成函数，默认为None

        Returns:
            Callable: 装饰器函数
        """
        cache: dict[str, tuple[object, float]] = {}
        cache_keys: list[str] = []

        def decorator(func: Callable[_P, _R]) -> Callable[_P, _R]:
            @functools.wraps(func)
            def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
                # 生成缓存键
                if key_func:
                    cache_key = key_func(*args, **kwargs)
                else:
                    cache_key = self._generate_cache_key(func, *args, **kwargs)

                # 检查缓存
                if cache_key in cache:
                    cached_value, timestamp = cache[cache_key]

                    # 检查TTL
                    if ttl is None or (time.time() - timestamp) < ttl:
                        self._logger.debug("缓存命中: %s -> %s", func.__name__, cache_key)
                        return cast(_R, cached_value)
                    else:
                        # 缓存过期，移除
                        del cache[cache_key]
                        cache_keys.remove(cache_key)

                # 执行函数并缓存结果
                result = func(*args, **kwargs)

                # 检查缓存大小
                if len(cache) >= max_size:
                    # 移除最旧的缓存项
                    oldest_key = cache_keys.pop(0)
                    del cache[oldest_key]

                # 添加新缓存项
                cache[cache_key] = (result, time.time())
                cache_keys.append(cache_key)

                self._logger.debug("缓存添加: %s -> %s", func.__name__, cache_key)

                return result

            return wrapper

        return decorator

    def timeit(self, log_level: str = "DEBUG") -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
        """性能计时装饰器

        Args:
            log_level: 日志级别，默认为DEBUG

        Returns:
            Callable: 装饰器函数
        """

        def decorator(func: Callable[_P, _R]) -> Callable[_P, _R]:
            @functools.wraps(func)
            def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
                start_time = time.time()

                try:
                    result = func(*args, **kwargs)
                    return result
                finally:
                    end_time = time.time()
                    execution_time = end_time - start_time

                    log_method = getattr(self._logger, log_level.lower())
                    log_method("函数 %s 执行时间: %.4f 秒", func.__name__, execution_time)

            return wrapper

        return decorator

    def log_call(
        self, log_args: bool = False, log_result: bool = False, log_level: str = "DEBUG"
    ) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
        """日志记录装饰器

        Args:
            log_args: 是否记录参数，默认为False
            log_result: 是否记录结果，默认为False
            log_level: 日志级别，默认为DEBUG

        Returns:
            Callable: 装饰器函数
        """

        def decorator(func: Callable[_P, _R]) -> Callable[_P, _R]:
            @functools.wraps(func)
            def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
                log_method = getattr(self._logger, log_level.lower())

                # 记录函数调用
                call_info = f"调用函数: {func.__name__}"

                if log_args:
                    call_info += f" 参数: args={args}, kwargs={kwargs}"

                log_method(call_info)

                try:
                    result = func(*args, **kwargs)

                    if log_result:
                        log_method("函数 %s 返回结果: %s", func.__name__, result)

                    return result
                except DECORATOR_WRAPPER_RECOVERABLE_EXCEPTIONS as e:
                    self._logger.error("函数 %s 执行失败: %s", func.__name__, e)
                    raise

            return wrapper

        return decorator

    def validate_input(
        self, validator_func: Callable[_P, bool], error_message: str = "输入验证失败"
    ) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
        """输入验证装饰器

        Args:
            validator_func: 验证函数
            error_message: 错误消息，默认为"输入验证失败"

        Returns:
            Callable: 装饰器函数
        """

        def decorator(func: Callable[_P, _R]) -> Callable[_P, _R]:
            @functools.wraps(func)
            def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
                # 验证输入
                if not validator_func(*args, **kwargs):
                    raise ValueError(error_message)

                return func(*args, **kwargs)

            return wrapper

        return decorator

    def singleton(self, cls: type[_T]) -> Callable[..., _T]:
        """单例装饰器

        Args:
            cls: 要装饰的类

        Returns:
            Type: 装饰后的类
        """
        instances: dict[type[_T], _T] = {}

        @functools.wraps(cls)
        def wrapper(*args: object, **kwargs: object) -> _T:
            if cls not in instances:
                instances[cls] = cls(*args, **kwargs)
            return instances[cls]

        return wrapper

    def _generate_cache_key(
        self, func: Callable[..., object], *args: object, **kwargs: object
    ) -> str:
        """生成缓存键

        Args:
            func: 函数
            args: 位置参数
            kwargs: 关键字参数

        Returns:
            str: 缓存键
        """
        # 基于函数名和参数生成缓存键
        key_parts = [func.__module__, func.__name__]

        # 添加位置参数
        for arg in args:
            key_parts.append(str(arg))

        # 添加关键字参数
        for key, value in sorted(kwargs.items()):
            key_parts.append(f"{key}={value}")

        return "::".join(key_parts)


# 全局装饰器工具实例
_default_decorator_utils = DecoratorUtils()


def retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: type[Exception] | tuple[type[Exception], ...] = Exception,
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """全局重试装饰器

    Args:
        max_attempts: 最大重试次数，默认为3
        delay: 初始延迟时间（秒），默认为1.0
        backoff: 退避因子，默认为2.0
        exceptions: 需要重试的异常类型，默认为所有异常

    Returns:
        Callable: 装饰器函数
    """
    return _default_decorator_utils.retry(max_attempts, delay, backoff, exceptions)


def cache_result(
    max_size: int = 1000,
    ttl: float | None = None,
    key_func: Callable[..., str] | None = None,
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """全局缓存结果装饰器

    Args:
        max_size: 最大缓存大小，默认为1000
        ttl: 缓存生存时间（秒），None表示永不过期
        key_func: 缓存键生成函数，默认为None

    Returns:
        Callable: 装饰器函数
    """
    return _default_decorator_utils.cache_result(max_size, ttl, key_func)


@overload
def timeit(func: Callable[_P, _R], log_level: str = "DEBUG") -> Callable[_P, _R]: ...


@overload
def timeit(
    func: str | None = None, log_level: str = "DEBUG"
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]: ...


def timeit(
    func: Callable[_P, _R] | str | None = None, log_level: str = "DEBUG"
) -> Callable[_P, _R] | Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """全局性能计时装饰器

    兼容两种用法：
    - `@timeit`（直接作为装饰器使用）
    - `@timeit(log_level="INFO")` 或 `@timeit("INFO")`

    注意：契约/单测口径要求向 stdout 输出计时信息（便于 CLI/测试捕获）。
    """

    # 兼容 `@timeit("INFO")`
    if isinstance(func, str):
        log_level = func
        func = None

    def decorator(target: Callable[_P, _R]) -> Callable[_P, _R]:
        @functools.wraps(target)
        def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            start_time = time.time()
            try:
                return target(*args, **kwargs)
            finally:
                execution_time = time.time() - start_time
                # stdout 输出（测试会捕获并断言包含函数名）
                sys.stdout.write(f"{target.__name__} 执行时间: {execution_time:.4f} 秒\n")
                # 同时保留 logger 行为
                log_method = getattr(logging.getLogger(__name__), log_level.lower(), None)
                if callable(log_method):
                    log_method("函数 %s 执行时间: %.4f 秒", target.__name__, execution_time)

        return wrapper

    # `@timeit`
    if callable(func):
        return decorator(func)

    # `@timeit()` 或 `@timeit(log_level=...)`
    return decorator


def log_call(
    log_args: bool = False, log_result: bool = False, log_level: str = "DEBUG"
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """全局日志记录装饰器

    Args:
        log_args: 是否记录参数，默认为False
        log_result: 是否记录结果，默认为False
        log_level: 日志级别，默认为DEBUG

    Returns:
        Callable: 装饰器函数
    """
    return _default_decorator_utils.log_call(log_args, log_result, log_level)


def validate_input(
    validator_func: Callable[_P, bool], error_message: str = "输入验证失败"
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """全局输入验证装饰器

    Args:
        validator_func: 验证函数
        error_message: 错误消息，默认为"输入验证失败"

    Returns:
        Callable: 装饰器函数
    """
    return _default_decorator_utils.validate_input(validator_func, error_message)


def singleton(cls: type[_T]) -> Callable[..., _T]:
    """全局单例装饰器

    Args:
        cls: 要装饰的类

    Returns:
        Type: 装饰后的类
    """
    return _default_decorator_utils.singleton(cls)

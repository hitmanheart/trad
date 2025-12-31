"""装饰器工具模块"""

import functools
import logging
import time
from collections.abc import Callable
from typing import Any, ParamSpec, TypeVar

logger = logging.getLogger(__name__)
P = ParamSpec("P")
R = TypeVar("R")


def timer_decorator(func: Callable[P, R]) -> Callable[P, R]:
    """一个装饰器，用于打印被装饰函数的执行时间"""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        """包装函数以计时执行"""
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            return result
        finally:
            end_time = time.time()
            logger.info("函数 %s 执行耗时 %.4f 秒", func.__name__, end_time - start_time)

    return wrapper


# 导出接口
__all__ = ["timer_decorator"]

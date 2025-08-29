import logging
import time


def timer_decorator(func):
    """计时器装饰器，用于记录函数执行时间

    Args:
        func (function): 被装饰的函数

    Returns:
        function: 装饰后的函数
    """

    def wrapper(*args, **kwargs):
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        execution_time = end_time - start_time

        logger = logging.getLogger(func.__name__)
        logger.info(f"函数 {func.__name__} 执行时间: {execution_time:.4f} 秒")
        return result

    return wrapper

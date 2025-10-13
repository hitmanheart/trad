"""装饰器模块
提供统一的装饰器接口，包括：
- 数据异常处理装饰器
- 缓存异常处理装饰器
- 其他通用装饰器
注意：实际实现已迁移到core.exception_handlers，此模块提供向后兼容性。
"""

# 从core.exception_handlers 导入装饰器
# 从core.utils.decorators 导入通用装饰器
from zinfra.exception_handlers import (
    ExceptionHandlingStrategy,
    api_exception_handler,
    cache_exception_handler,
    data_exception_handler,
    exception_handler,
    service_exception_handler,
    strategy_exception_handler,
    ui_exception_handler,
)
from zservices.utils.decorators import timer_decorator

__all__ = [
    "ExceptionHandlingStrategy",
    "api_exception_handler",
    "cache_exception_handler",
    "data_exception_handler",
    "exception_handler",
    "service_exception_handler",
    "strategy_exception_handler",
    "timer_decorator",
    "ui_exception_handler",
]

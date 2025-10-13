"""数据异常处理装饰器

注意：此模块仅为向后兼容性而存在
实际实现已迁移到 core.exception_handlers 模块中
"""

# 从新位置导入实际实现
from zinfra.exception_handlers import (
    ExceptionHandlingStrategy,
    data_exception_handler,
)

__all__ = [
    "ExceptionHandlingStrategy",
    "data_exception_handler",
]

"""Error Types Module

错误类型模块，提供系统中所有错误相关的类型定义。
该模块已迁移到 share/types/error_types.py，此文件保留用于向后兼容。"""

# 从统一类型包导入，保持向后兼容
from share.types.error_types import (
    ERROR_CATEGORY_MAPPING,
    ERROR_SEVERITY_MAPPING,
    ErrorCategory,
    ErrorSeverity,
    get_error_category,
    get_error_severity,
)

__all__ = [
    "ErrorSeverity",
    "ErrorCategory",
    "ERROR_CATEGORY_MAPPING",
    "ERROR_SEVERITY_MAPPING",
    "get_error_category",
    "get_error_severity",
]

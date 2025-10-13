"""共享层工具模块

提供跨模块共享的工具函数，避免循环依赖。
"""

from .trace_utils import (
    generate_short_trace_id,
    generate_trace_id,
    generate_uuid_trace_id,
    validate_trace_id,
)

__all__ = [
    "generate_short_trace_id",
    "generate_trace_id",
    "generate_uuid_trace_id",
    "validate_trace_id",
]

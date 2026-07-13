"""共享层工具模块

提供跨模块共享的工具函数，避免循环依赖。
"""

from .json_mapping import as_json_dict, as_json_dict_from_dict
from .trace_utils import (
    generate_short_trace_id,
    generate_trace_id,
    generate_uuid_trace_id,
    validate_trace_id,
)
from .utc_time import utc_now

__all__ = [
    "generate_short_trace_id",
    "generate_trace_id",
    "generate_uuid_trace_id",
    "as_json_dict",
    "as_json_dict_from_dict",
    "utc_now",
    "validate_trace_id",
]

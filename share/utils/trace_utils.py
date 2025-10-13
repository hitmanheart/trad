"""共享层跟踪工具模块

提供独立的跟踪ID生成功能，避免循环依赖。
遵循零依赖原则，可被所有层级安全导入。
"""

import os
import uuid
from datetime import datetime


def generate_trace_id(prefix: str | None = None) -> str:
    """生成唯一的跟踪ID
    
    Args:
        prefix: 可选的前缀
        
    Returns:
        str: 格式为 [PREFIX_]YYYYMMDD_HHMMSS_PID 的唯一跟踪ID

    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()

    if prefix:
        return f"{prefix}_{timestamp}_{pid}"
    return f"{timestamp}_{pid}"


def generate_uuid_trace_id() -> str:
    """生成基于UUID的跟踪ID
    
    Returns:
        str: UUID格式的跟踪ID

    """
    return str(uuid.uuid4())


def generate_short_trace_id() -> str:
    """生成短格式的跟踪ID
    
    Returns:
        str: 格式为 HHMMSS_PID 的短跟踪ID

    """
    timestamp = datetime.now().strftime("%H%M%S")
    pid = os.getpid()
    return f"{timestamp}_{pid}"


def validate_trace_id(trace_id: str) -> bool:
    """验证跟踪ID格式是否有效
    
    Args:
        trace_id: 要验证的跟踪ID
        
    Returns:
        bool: 是否为有效格式

    """
    if not trace_id or not isinstance(trace_id, str):
        return False

    # 检查UUID格式
    try:
        uuid.UUID(trace_id)
        return True
    except ValueError:
        pass

    # 检查时间戳格式
    parts = trace_id.split("_")
    if len(parts) >= 3:
        # 检查时间戳部分
        timestamp_part = parts[-2]
        if len(timestamp_part) in [6, 8, 15]:  # HHMMSS, YYYYMMDD, YYYYMMDD_HHMMSS
            return timestamp_part.isdigit()

    return False

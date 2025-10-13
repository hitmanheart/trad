"""跟踪工具模块

提供独立的跟踪ID生成功能，避免循环依赖。
"""

import os
from datetime import datetime


def generate_trace_id() -> str:
    """生成唯一的跟踪ID
    
    Returns:
        str: 格式为 YYYYMMDD_HHMMSS_PID 的唯一跟踪ID

    """
    return f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"

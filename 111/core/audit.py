"""审计日志模块"""

import json
import os

from datetime import datetime
from typing import Any, Dict, Optional


def generate_trace_id() -> str:
    """生成唯一的跟踪ID"""
    return f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"


class AuditLogger:
    """审计日志记录器"""

    def __init__(self, log_dir: str = "logs"):
        """初始化审计日志记录器"""
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)

    def log(
        self,
        stage: str,
        event: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
    ) -> str:
        """
        记录审计日志
        - 兼容旧签名：log(stage, data)
        - 新签名：log(stage=..., event=..., data=..., trace_id=...)
        返回：trace_id，便于调用方串联上下文
        """
        # 兼容旧签名（第二个位置参数是 data 字典）
        if data is None and isinstance(event, dict):
            data, event = event, None

        if trace_id is None:
            trace_id = generate_trace_id()

        data = data or {}

        log_entry: Dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "trace_id": trace_id,
            "stage": stage,
            "data": data,
        }
        if event is not None:
            log_entry["event"] = event

        log_file = os.path.join(self.log_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"写入审计日志失败: {e}")
        return trace_id


# 创建全局审计日志实例
audit_logger = AuditLogger()

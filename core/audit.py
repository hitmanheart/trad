import json
import os
import uuid

from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger


def generate_trace_id() -> str:
    """生成一个唯一的跟踪ID。"""
    return str(uuid.uuid4())


class AuditLogger:
    """
    提供一个用于记录和管理审计日志的中央服务。
    """

    def __init__(self, log_dir: Optional[Path | str] = None):
        if log_dir is None:
            # 使用相对路径而不是绝对路径
            log_dir = os.path.join(os.getcwd(), "logs", "audit")
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl"
        logger.info(f"审计日志服务初始化完成，日志将写入: {self.log_file}")

    def _generate_trace_id(self) -> str:
        """生成一个唯一的跟踪ID。"""
        return generate_trace_id()

    def log(self, stage: str, event: str, data: dict, trace_id: str | None = None) -> str:
        """
        记录一条审计日志。

        Args:
            stage (str): 交易流程的阶段 (例如: rebalance_signals, gate_decision)。
            event (str): 事件的具体名称 (例如: before_rebalance, after_rebalance)。
            data (dict): 与事件相关的上下文数据。
            trace_id (str | None, optional): 用于关联一系列事件的跟踪ID。如果未提供，将生成一个新的ID。

        Returns:
            str: 本次日志使用的跟踪ID。
        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        log_entry = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            "stage": stage,
            "event": event,
            "data": data,
        }

        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.error(f"写入审计日志失败: {e}")
            logger.error(f"失败的日志条目: {log_entry}")

        return trace_id


# 创建一个单例实例，方便在整个应用中调用
audit_logger = AuditLogger()

"""审计日志模块

统一审计日志格式标准:
1. 所有审计日志必须包含trace_id用于链路追踪
2. 统一的日志结构: timestamp, trace_id, stage, event, data, level
3. 支持不同级别的审计日志: INFO, WARN, ERROR
4. 提供便捷方法用于异常审计和操作审计
"""

import json
import os
import traceback
from datetime import datetime
from enum import Enum
from typing import Any


class AuditLevel(Enum):
    """审计日志级别"""

    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"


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
        event: str | None = None,
        data: dict[str, Any] | None = None,
        trace_id: str | None = None,
        level: AuditLevel | str = AuditLevel.INFO,
    ) -> str:
        """
        记录审计日志
        - 兼容旧签名: log(stage, data)
        - 新签名: log(stage=..., event=..., data=..., trace_id=..., level=...)
        返回: trace_id, 便于调用方串联上下文
        """
        # 兼容旧签名（第二个位置参数是 data 字典）
        if data is None and isinstance(event, dict):
            data, event = event, None

        if trace_id is None:
            trace_id = generate_trace_id()

        data = data or {}

        # 统一级别格式
        if isinstance(level, AuditLevel):
            level_str = level.value
        else:
            level_str = str(level).upper()

        log_entry: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "trace_id": trace_id,
            "stage": stage,
            "level": level_str,
            "data": data,
        }
        if event is not None:
            log_entry["event"] = event

        self._write_log_entry(log_entry)
        return trace_id

    def log_exception(
        self,
        stage: str,
        exception: Exception,
        operation: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
        additional_data: dict[str, Any] | None = None,
    ) -> str:
        """
        记录异常审计日志

        Args:
            stage: 异常发生的阶段
            exception: 异常对象
            operation: 操作名称
            module: 模块名称
            trace_id: 追踪ID
            additional_data: 额外数据

        Returns:
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        exception_data = {
            "error_type": type(exception).__name__,
            "error_message": str(exception),
            "stack_trace": traceback.format_exc(),
        }

        if operation:
            exception_data["operation"] = operation
        if module:
            exception_data["module"] = module
        if additional_data:
            exception_data.update(additional_data)

        return self.log(
            stage=stage,
            event="exception_occurred",
            data=exception_data,
            trace_id=trace_id,
            level=AuditLevel.ERROR,
        )

    def log_operation(
        self,
        stage: str,
        operation: str,
        result: str,
        trace_id: str | None = None,
        duration_ms: float | None = None,
        additional_data: dict[str, Any] | None = None,
        level: AuditLevel | str = AuditLevel.INFO,
    ) -> str:
        """
        记录操作审计日志

        Args:
            stage: 操作阶段
            operation: 操作名称
            result: 操作结果 (success/failure/warning)
            trace_id: 追踪ID
            duration_ms: 操作耗时（毫秒）
            additional_data: 额外数据
            level: 日志级别

        Returns:
            trace_id: 追踪ID
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        operation_data = {
            "operation": operation,
            "result": result,
        }

        if duration_ms is not None:
            operation_data["duration_ms"] = duration_ms
        if additional_data:
            operation_data.update(additional_data)

        return self.log(
            stage=stage,
            event="operation_completed",
            data=operation_data,
            trace_id=trace_id,
            level=level,
        )

    def _write_log_entry(self, log_entry: dict[str, Any]) -> None:
        """写入日志条目到文件"""
        log_file = os.path.join(self.log_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False, default=str) + "\n")
        except Exception as e:
            print(f"写入审计日志失败: {e}")


# 创建全局审计日志实例
audit_logger = AuditLogger()

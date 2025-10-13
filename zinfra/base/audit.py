#!/usr/bin/env python3
"""审计日志模块

统一审计日志格式标准:
1. 所有审计日志必须包含trace_id用于链路追踪
2. 统一的日志结构: timestamp, trace_id, stage, event, data, level
3. 支持不同级别的审计日志: INFO, WARN, ERROR
4. 提供便捷方法用于异常审计和操作审计
"""

import json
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
    """生成唯一的追踪ID"""
    import uuid
    return str(uuid.uuid4())


class AuditLogger:
    """审计日志记录器

    提供统一的审计日志记录功能，支持：
    1. 结构化日志输出
    2. 链路追踪
    3. 异常审计
    4. 操作审计
    """

    def __init__(self, logger_name: str = "audit"):
        self.logger_name = logger_name
        self.trace_id = generate_trace_id()

    def _format_log(self, level: AuditLevel, stage: str, event: str, data: Any = None) -> str:
        """格式化日志消息"""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "trace_id": self.trace_id,
            "logger": self.logger_name,
            "level": level.value,
            "stage": stage,
            "event": event,
            "data": data,
        }
        return json.dumps(log_entry, ensure_ascii=False, default=str)

    def info(self, stage: str, event: str, data: Any | None = None):
        """记录信息级别审计日志"""
        log_msg = self._format_log(AuditLevel.INFO, stage, event, data)
        print(f"[AUDIT-INFO] {log_msg}")

    def warn(self, stage: str, event: str, data: Any | None = None):
        """记录警告级别审计日志"""
        log_msg = self._format_log(AuditLevel.WARN, stage, event, data)
        print(f"[AUDIT-WARN] {log_msg}")

    def error(self, stage: str, event: str,
              data: Any | None = None,
              exception: Exception | None = None):
        """记录错误级别审计日志"""
        error_data = data or {}
        if exception:
            error_data.update({
                "exception_type": type(exception).__name__,
                "exception_message": str(exception),
                "traceback": traceback.format_exc(),
            })

        log_msg = self._format_log(AuditLevel.ERROR, stage, event, error_data)
        print(f"[AUDIT-ERROR] {log_msg}")

    def audit_operation(self, operation: str, params: dict | None = None, result: Any = None):
        """审计操作执行"""
        audit_data = {
            "operation": operation,
            "parameters": params or {},
            "result": result,
        }
        self.info("operation", "execute", audit_data)

    def audit_exception(self, stage: str, exception: Exception, context: dict | None = None):
        """审计异常发生"""
        self.error(stage, "exception_occurred", context, exception)

    def set_trace_id(self, trace_id: str):
        """设置追踪ID"""
        self.trace_id = trace_id

    def get_trace_id(self) -> str:
        """获取当前追踪ID"""
        return self.trace_id


# 全局审计日志实例
audit_logger = AuditLogger("global")


def audit_stage(stage_name: str):
    """阶段审计装饰器"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            trace_id = generate_trace_id()
            audit_logger.set_trace_id(trace_id)

            # 记录阶段开始
            audit_logger.info(stage_name, "stage_start", {
                "function": func.__name__,
                "args": str(args)[:200],  # 限制参数长度
                "kwargs": str(kwargs)[:200],
            })

            try:
                result = func(*args, **kwargs)
                # 记录阶段成功
                audit_logger.info(stage_name, "stage_success", {
                    "function": func.__name__,
                    "result_type": type(result).__name__,
                })
                return result
            except Exception as e:
                # 记录阶段失败
                audit_logger.audit_exception(stage_name, e, {
                    "function": func.__name__,
                    "args": str(args)[:200],
                    "kwargs": str(kwargs)[:200],
                })
                raise

        return wrapper
    return decorator


def audit_data_operation(operation_type: str):
    """数据操作审计装饰器"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            # 记录数据操作开始
            audit_logger.audit_operation(f"{operation_type}_{func.__name__}", {
                "args_count": len(args),
                "kwargs_keys": list(kwargs.keys()),
            })

            try:
                result = func(*args, **kwargs)
                # 记录操作成功
                audit_logger.info("data_operation", f"{operation_type}_success", {
                    "function": func.__name__,
                    "result_size": len(result) if hasattr(result, "__len__") else None,
                })
                return result
            except Exception as e:
                # 记录操作失败
                audit_logger.audit_exception("data_operation", e, {
                    "operation_type": operation_type,
                    "function": func.__name__,
                })
                raise

        return wrapper
    return decorator

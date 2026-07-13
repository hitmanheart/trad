"""审计模块

提供审计功能，包括操作日志记录、审计追踪、安全审计等功能。
"""

import logging
import uuid
from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from pathlib import Path

from share.exceptions.core_exceptions import AuditError
from share.interfaces.i_audit_service import (
    AuditAction as ShareAuditAction,
    AuditLevel as ShareAuditLevel,
    IAuditService,
)
from share.types import AuditLevel

from ..logging.log_config import (
    get_audit_logger as get_formal_audit_logger,
    get_logger as get_formal_logger,
)

JsonDict = dict[str, object]


def generate_trace_id() -> str:
    """生成追踪ID

    Returns:
        str: 唯一的追踪ID
    """
    return str(uuid.uuid4())


class AuditAction(Enum):
    """审计操作枚举"""

    CREATE = "CREATE"
    READ = "READ"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    EXECUTE = "EXECUTE"
    LOGIN = "LOGIN"
    LOGOUT = "LOGOUT"
    ACCESS = "ACCESS"
    MODIFY = "MODIFY"


class AuditRecord:
    """审计记录类

    表示单个审计记录，包含审计相关的所有信息。
    """

    def __init__(
        self,
        action: AuditAction,
        resource: str,
        user_id: str | None = None,
        level: AuditLevel = AuditLevel.INFO,
        details: Mapping[str, object] | None = None,
        timestamp: datetime | None = None,
    ) -> None:
        """初始化审计记录

        Args:
            action: 审计操作
            resource: 资源标识符
            user_id: 用户ID，默认为None
            level: 审计级别，默认为INFO
            details: 详细信息，默认为None
            timestamp: 时间戳，默认为当前时间
        """
        self.action = action
        self.resource = resource
        self.user_id = user_id
        self.level = level
        self.details: JsonDict = dict(details or {})
        self.timestamp = timestamp or datetime.now()

    def to_dict(self) -> JsonDict:
        """转换为字典格式

        Returns:
            JsonDict: 字典格式的审计记录
        """
        return {
            "action": self.action.value,
            "resource": self.resource,
            "user_id": self.user_id,
            "level": self.level.value,
            "details": self.details,
            "timestamp": self.timestamp.isoformat(),
        }

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 字符串格式的审计记录
        """
        # 处理action可能是字符串或枚举的情况
        action_str = self.action.value if hasattr(self.action, "value") else str(self.action)
        level_str = self.level.value if hasattr(self.level, "value") else str(self.level)

        return f"[{self.timestamp}] {level_str}: {action_str} {self.resource} by {self.user_id}"


class AuditLogger:
    """审计日志记录器

    提供审计日志的记录和管理功能。
    """

    def __init__(
        self, logger_name: str = "audit", log_file: str | None = None, max_records: int = 10000
    ) -> None:
        """初始化审计日志记录器

        Args:
            logger_name: 日志记录器名称，默认为'audit'
            log_file: 日志文件路径，默认为None
            max_records: 最大记录数，默认为10000
        """
        self._logger_name = logger_name
        self._logger = logging.getLogger(logger_name)
        self._log_file = log_file
        self._max_records = max_records
        self._records: list[AuditRecord] = []

        # 配置日志记录器
        self._setup_logger()

    def log(
        self,
        action: AuditAction | None = None,
        resource: str | None = None,
        user_id: str | None = None,
        level: AuditLevel = AuditLevel.INFO,
        details: Mapping[str, object] | None = None,
        *,
        # 迁移期兼容：允许以 (stage, trace_id, data) 形式记录审计
        stage: str | None = None,
        event: str | None = None,
        trace_id: str | None = None,
        data: Mapping[str, object] | None = None,
    ) -> None:
        """记录审计日志

        Args:
            action: 审计操作
            resource: 资源标识符
            user_id: 用户ID，默认为None
            level: 审计级别，默认为INFO
            details: 详细信息，默认为None
        """
        try:
            if stage is not None:
                action = action or AuditAction.EXECUTE
                resource = resource or stage
                merged_details = dict(details or {})
                merged_details.update({"trace_id": trace_id, "event": event, "data": data})
                details = merged_details

            if action is None or resource is None:
                raise ValueError("action/resource are required")

            record = AuditRecord(action, resource, user_id, level, details)

            # 添加到内存记录
            self._add_record(record)

            # 记录到日志系统
            self._log_to_system(record)

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            raise AuditError(f"记录审计日志失败: {e}") from e

    def get_records(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        action: AuditAction | None = None,
        level: AuditLevel | None = None,
        user_id: str | None = None,
    ) -> list[AuditRecord]:
        """获取审计记录

        Args:
            start_time: 开始时间，默认为None
            end_time: 结束时间，默认为None
            action: 审计操作，默认为None
            level: 审计级别，默认为None
            user_id: 用户ID，默认为None

        Returns:
            List[AuditRecord]: 审计记录列表
        """
        filtered_records = self._records.copy()

        # 按时间过滤
        if start_time:
            filtered_records = [r for r in filtered_records if r.timestamp >= start_time]

        if end_time:
            filtered_records = [r for r in filtered_records if r.timestamp <= end_time]

        # 按操作过滤
        if action:
            filtered_records = [r for r in filtered_records if r.action == action]

        # 按级别过滤
        if level:
            filtered_records = [r for r in filtered_records if r.level == level]

        # 按用户ID过滤
        if user_id:
            filtered_records = [r for r in filtered_records if r.user_id == user_id]

        return filtered_records

    def clear_records(self) -> None:
        """清除所有审计记录"""
        self._records.clear()

    def export_records(self, file_path: str, format: str = "json") -> None:
        """导出审计记录

        Args:
            file_path: 文件路径
            format: 导出格式，默认为'json'

        Raises:
            AuditError: 如果导出失败
        """
        try:
            records_data = [record.to_dict() for record in self._records]

            if format == "json":
                import json

                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(records_data, f, ensure_ascii=False, indent=2)
            else:
                raise ValueError(f"不支持的导出格式: {format}")

        except (OSError, TypeError, ValueError, AttributeError) as e:
            raise AuditError(f"导出审计记录失败: {e}") from e

    def _add_record(self, record: AuditRecord) -> None:
        """添加审计记录到内存

        Args:
            record: 审计记录
        """
        self._records.append(record)

        # 检查记录数量限制
        if len(self._records) > self._max_records:
            # 移除最旧的记录
            self._records.pop(0)

    def _log_to_system(self, record: AuditRecord) -> None:
        """记录到日志系统

        Args:
            record: 审计记录
        """
        log_message = str(record)

        # 根据级别记录日志
        if record.level == AuditLevel.INFO:
            self._logger.info(log_message)
        elif record.level == AuditLevel.WARNING:
            self._logger.warning(log_message)
        elif record.level == AuditLevel.ERROR:
            self._logger.error(log_message)
        elif record.level == AuditLevel.CRITICAL:
            self._logger.critical(log_message)

    def log_exception(
        self,
        exception: Exception,
        context: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> None:
        """记录异常审计日志

        Args:
            exception: 异常对象
            context: 上下文信息，默认为None
            trace_id: 追踪ID，默认为None
        """
        details: JsonDict = {
            "exception_type": type(exception).__name__,
            "exception_message": str(exception),
            "trace_id": trace_id or generate_trace_id(),
        }

        if context:
            details.update(context)

        self.log(
            action=AuditAction.EXECUTE,
            resource="exception_handler",
            level=AuditLevel.ERROR,
            details=details,
        )

    # ========== 迁移期兼容：历史调用形状收敛 ==========
    def log_event(
        self,
        *,
        trace_id: str,
        stage: str,
        event_type: str,
        data: Mapping[str, object] | None = None,
    ) -> None:
        """兼容接口：以 (stage, event_type, trace_id, data) 形式记录审计事件。"""
        self.log(stage=stage, event=event_type, trace_id=trace_id, data=data)

    def log_error(
        self,
        *,
        trace_id: str,
        stage: str,
        error: str,
        error_type: str | None = None,
        data: Mapping[str, object] | None = None,
    ) -> None:
        """兼容接口：以结构化方式记录错误审计事件。"""
        merged: JsonDict = {"error": error}
        if error_type is not None:
            merged["error_type"] = error_type
        if data:
            merged.update(data)
        self.log(stage=stage, event="error", trace_id=trace_id, data=merged)

    def log_metrics(
        self,
        *,
        trace_id: str,
        stage: str,
        metrics: dict[str, float],
    ) -> None:
        """兼容接口：记录训练/评估指标。"""
        self.log(stage=stage, event="metrics", trace_id=trace_id, data={"metrics": metrics})

    def log_analysis(self, *, trace_id: str, stage: str, data: Mapping[str, object]) -> None:
        """兼容接口：记录分析类审计事件。"""
        self.log(stage=stage, event="analysis", trace_id=trace_id, data=data)

    def log_selection(self, data: Mapping[str, object]) -> None:
        """兼容接口：记录选股/筛选结果（旧代码可能只传一个 dict）。"""
        trace_id = str(data.get("trace_id") or generate_trace_id())
        stage = str(data.get("stage") or "selection")
        self.log(stage=stage, event="selection", trace_id=trace_id, data=data)

    def error(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> str:
        """记录错误级别审计日志

        Args:
            stage: 阶段名称
            event: 事件名称
            data: 附加数据，默认为None
            trace_id: 追踪ID，默认为None

        Returns:
            str: 追踪ID
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        details: JsonDict = {"stage": stage, "event": event, "trace_id": trace_id}
        if data:
            details.update(data)

        self.log(
            action=AuditAction.EXECUTE,
            resource=f"{stage}_{event}",
            level=AuditLevel.ERROR,
            details=details,
        )
        return trace_id

    def info(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> str:
        """记录信息级别审计日志

        Args:
            stage: 阶段名称
            event: 事件名称
            data: 附加数据，默认为None
            trace_id: 追踪ID，默认为None

        Returns:
            str: 追踪ID
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        details: JsonDict = {"stage": stage, "event": event, "trace_id": trace_id}
        if data:
            details.update(data)

        self.log(
            action=AuditAction.EXECUTE,
            resource=f"{stage}_{event}",
            level=AuditLevel.INFO,
            details=details,
        )
        return trace_id

    def warning(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object] | None = None,
        trace_id: str | None = None,
    ) -> str:
        """记录警告级别审计日志

        Args:
            stage: 阶段名称
            event: 事件名称
            data: 附加数据，默认为None
            trace_id: 追踪ID，默认为None

        Returns:
            str: 追踪ID
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        details: JsonDict = {"stage": stage, "event": event, "trace_id": trace_id}
        if data:
            details.update(data)

        self.log(
            action=AuditAction.EXECUTE,
            resource=f"{stage}_{event}",
            level=AuditLevel.WARNING,
            details=details,
        )
        return trace_id

    def audit_exception(
        self,
        exception: Exception,
        context: Mapping[str, object] | None = None,
        trace_id: str | None = None,
        *,
        stage: str | None = None,
    ) -> str:
        """记录异常审计日志（返回trace_id）

        Args:
            exception: 异常对象
            context: 上下文信息，默认为None
            trace_id: 追踪ID，默认为None
            stage: 可选阶段名（用于与 info/warning/error 的 stage 对齐）

        Returns:
            str: 追踪ID
        """
        if stage is not None:
            context = {**(context or {}), "stage": stage}
        if trace_id is None:
            trace_id = generate_trace_id()

        self.log_exception(exception, context, trace_id)
        return trace_id

    def _setup_logger(self) -> None:
        """配置日志记录器"""
        if not self._log_file:
            self._logger = get_formal_audit_logger(self._logger_name, level="INFO")
            return

        self._logger = get_formal_logger(self._logger_name, level="INFO")
        target = str(Path(self._log_file).resolve())
        for handler in self._logger.handlers:
            if isinstance(handler, logging.FileHandler) and str(Path(handler.baseFilename).resolve()) == target:
                return

        formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        file_handler = logging.FileHandler(self._log_file, encoding="utf-8")
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        self._logger.addHandler(file_handler)


class AuditService(IAuditService):
    """share.interfaces.IAuditService 的正式默认运行时实现。"""

    def __init__(self, logger_name: str = "audit", log_file: str | None = None) -> None:
        self._audit_logger = AuditLogger(logger_name=logger_name, log_file=log_file)
        self._audit_context: dict[str, object] = {}
        self._active_sessions: dict[str, dict[str, object]] = {}

    def generate_trace_id(self) -> str:
        return str(uuid.uuid4())

    def log(
        self,
        stage: str,
        event: str,
        data: dict[str, object],
        trace_id: str | None = None,
        level: object = None,
    ) -> str:
        trace = trace_id or self.generate_trace_id()
        payload: dict[str, object] = {**(data or {}), "trace_id": trace}

        level_name = getattr(level, "name", None)
        if level_name in {"ERROR", "HIGH", "CRITICAL"}:
            self._audit_logger.error(stage=stage, event=event, data=payload, trace_id=trace)
        elif level_name in {"WARNING", "MEDIUM"}:
            self._audit_logger.warning(stage=stage, event=event, data=payload, trace_id=trace)
        elif level_name in {"INFO", "LOW"}:
            self._audit_logger.info(stage=stage, event=event, data=payload, trace_id=trace)
        elif isinstance(level, str):
            if level.lower() in {"error", "critical"}:
                self._audit_logger.error(stage=stage, event=event, data=payload, trace_id=trace)
            elif level.lower() in {"warning"}:
                self._audit_logger.warning(stage=stage, event=event, data=payload, trace_id=trace)
            else:
                self._audit_logger.info(stage=stage, event=event, data=payload, trace_id=trace)
        else:
            self._audit_logger.info(stage=stage, event=event, data=payload, trace_id=trace)

        return trace

    def log_exception(
        self,
        stage: str,
        exception: Exception,
        operation: str,
        module: str,
        trace_id: str | None = None,
        additional_data: dict[str, object] | None = None,
    ) -> str:
        trace = trace_id or self.generate_trace_id()
        context: dict[str, object] = {
            "operation": operation,
            "module": module,
            **(additional_data or {}),
        }
        return self._audit_logger.audit_exception(exception, context=context, trace_id=trace, stage=stage)

    def log_audit(
        self,
        action: ShareAuditAction,
        resource: str,
        level: ShareAuditLevel = ShareAuditLevel.MEDIUM,
        user_id: str | None = None,
        trace_id: str | None = None,
        **kwargs: object,
    ) -> None:
        level_mapping = {
            ShareAuditLevel.LOW: AuditLevel.INFO,
            ShareAuditLevel.MEDIUM: AuditLevel.WARNING,
            ShareAuditLevel.HIGH: AuditLevel.ERROR,
            ShareAuditLevel.CRITICAL: AuditLevel.CRITICAL,
        }
        action_mapping = {
            ShareAuditAction.CREATE: AuditAction.CREATE,
            ShareAuditAction.READ: AuditAction.READ,
            ShareAuditAction.UPDATE: AuditAction.UPDATE,
            ShareAuditAction.DELETE: AuditAction.DELETE,
            ShareAuditAction.EXECUTE: AuditAction.EXECUTE,
            ShareAuditAction.ACCESS: AuditAction.ACCESS,
        }

        audit_details = {**self._audit_context}
        raw_details = kwargs.pop("details", None)
        details = raw_details if isinstance(raw_details, Mapping) else None
        if details:
            audit_details.update(details)
        if kwargs:
            audit_details.update(kwargs)
        if trace_id:
            audit_details["trace_id"] = trace_id

        self._audit_logger.log(
            action=action_mapping.get(action, AuditAction.ACCESS),
            resource=resource,
            user_id=user_id,
            level=level_mapping.get(level, AuditLevel.INFO),
            details=audit_details,
        )

    def start_audit_session(self, session_id: str, user_id: str | None = None) -> str:
        trace_id = self.generate_trace_id()
        session_info: dict[str, object] = {
            "session_id": session_id,
            "user_id": user_id,
            "start_time": datetime.now().isoformat(),
            "trace_id": trace_id,
        }
        self._active_sessions[trace_id] = session_info
        self.log_audit(
            action=ShareAuditAction.ACCESS,
            resource=f"session:{session_id}",
            user_id=user_id,
            level=ShareAuditLevel.LOW,
            trace_id=trace_id,
            event="session_start",
        )
        return trace_id

    def end_audit_session(self, trace_id: str, status: str = "success") -> None:
        if trace_id in self._active_sessions:
            session_info = self._active_sessions[trace_id]
            session_info["end_time"] = datetime.now().isoformat()
            session_info["status"] = status
            session_user_id = session_info.get("user_id")
            self.log_audit(
                action=ShareAuditAction.ACCESS,
                resource=f"session:{session_info['session_id']}",
                user_id=session_user_id if isinstance(session_user_id, str) else None,
                level=ShareAuditLevel.LOW,
                trace_id=trace_id,
                event="session_end",
                status=status,
            )
            del self._active_sessions[trace_id]

    def log_performance_audit(
        self, operation: str, duration_ms: float, trace_id: str | None = None, **kwargs: object
    ) -> None:
        details: dict[str, object] = {"duration_ms": duration_ms, "event_type": "performance", **kwargs}
        self.log_audit(
            action=ShareAuditAction.EXECUTE,
            resource=f"performance:{operation}",
            level=ShareAuditLevel.LOW,
            trace_id=trace_id,
            details=details,
        )

    def log_security_audit(
        self,
        event: str,
        level: ShareAuditLevel,
        user_id: str | None = None,
        ip_address: str | None = None,
        trace_id: str | None = None,
        **kwargs: object,
    ) -> None:
        audit_details: dict[str, object] = {"event_type": "security", "security_event": event}
        if ip_address:
            audit_details["ip_address"] = ip_address
        audit_details.update(kwargs)
        self.log_audit(
            action=ShareAuditAction.ACCESS,
            resource=f"security:{event}",
            user_id=user_id,
            level=level,
            trace_id=trace_id,
            details=audit_details,
        )

    def get_audit_context(self) -> dict[str, object]:
        return self._audit_context.copy()

    def set_audit_context(self, **kwargs: object) -> None:
        self._audit_context.update(kwargs)

    def clear_audit_context(self) -> None:
        self._audit_context.clear()

    def get_audit_records(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: str | None = None,
        resource: str | None = None,
        action: ShareAuditAction | None = None,
        level: ShareAuditLevel | None = None,
        limit: int = 100,
    ) -> list[dict[str, object]]:
        records = self._audit_logger.get_records()
        filtered_records: list[dict[str, object]] = []
        for record in records:
            if user_id and record.user_id != user_id:
                continue
            if resource and record.resource != resource:
                continue
            record_dict = {
                "timestamp": record.timestamp,
                "action": record.action.value if hasattr(record.action, "value") else str(record.action),
                "resource": record.resource,
                "user_id": record.user_id,
                "level": record.level.value if hasattr(record.level, "value") else str(record.level),
                "details": record.details or {},
            }
            filtered_records.append(record_dict)
            if len(filtered_records) >= limit:
                break
        return filtered_records

    def clear_audit_records(self) -> None:
        self._audit_logger.clear_records()

    def export_audit_records(self, file_path: str, format: str = "json") -> bool:
        try:
            records = self.get_audit_records(limit=10000)
            import json

            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(records, f, indent=2, ensure_ascii=False)
            return True
        except (OSError, TypeError, ValueError):
            return False


# 全局审计日志记录器实例
_default_audit_logger = AuditLogger()

# 导出全局审计日志记录器实例，用于向后兼容
audit_logger = _default_audit_logger


def audit_log(
    action: AuditAction,
    resource: str,
    user_id: str | None = None,
    level: AuditLevel = AuditLevel.INFO,
    details: Mapping[str, object] | None = None,
) -> None:
    """全局审计日志记录函数

    Args:
        action: 审计操作
        resource: 资源标识符
        user_id: 用户ID，默认为None
        level: 审计级别，默认为INFO
        details: 详细信息，默认为None
    """
    _default_audit_logger.log(action, resource, user_id, level, details)


def get_audit_records(
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    action: AuditAction | None = None,
    level: AuditLevel | None = None,
    user_id: str | None = None,
) -> list[AuditRecord]:
    """全局获取审计记录函数

    Args:
        start_time: 开始时间，默认为None
        end_time: 结束时间，默认为None
        action: 审计操作，默认为None
        level: 审计级别，默认为None
        user_id: 用户ID，默认为None

    Returns:
        List[AuditRecord]: 审计记录列表
    """
    return _default_audit_logger.get_records(start_time, end_time, action, level, user_id)


def clear_audit_records() -> None:
    """全局清除审计记录函数"""
    _default_audit_logger.clear_records()


def export_audit_records(file_path: str, format: str = "json") -> None:
    """全局导出审计记录函数

    Args:
        file_path: 文件路径
        format: 导出格式，默认为'json'
    """
    _default_audit_logger.export_records(file_path, format)


def get_audit_logger() -> AuditLogger:
    """获取全局审计日志记录器

    Returns:
        AuditLogger: 审计日志记录器实例
    """
    return _default_audit_logger

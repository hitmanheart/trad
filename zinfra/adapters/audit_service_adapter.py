"""Audit Service Adapter Implementation

This module provides a concrete implementation of the IAuditService interface
using the existing AuditLogger from zinfra.base.audit.
"""

import uuid
from datetime import datetime

from share.interfaces.i_audit_service import AuditAction, AuditLevel, IAuditService
from zinfra.base.audit import AuditLogger


class AuditServiceAdapter(IAuditService):
    """Audit service adapter that implements IAuditService interface using AuditLogger."""

    def __init__(self, logger_name: str = "audit", log_file: str | None = None):
        """Initialize the audit service adapter.

        Args:
            logger_name: Logger name
            log_file: Log file path
        """
        self._audit_logger = AuditLogger(logger_name=logger_name, log_file=log_file)
        self._audit_context: dict[str, object] = {}
        self._active_sessions: dict[str, dict[str, object]] = {}

    def generate_trace_id(self) -> str:
        """Generate unique trace ID."""
        return str(uuid.uuid4())

    # ---- Legacy compatibility (zcore.rules.governance.ServiceGovernanceBase expects these) ----
    def log(
        self,
        stage: str,
        event: str,
        data: dict[str, object],
        trace_id: str | None = None,
        level: object = None,
    ) -> str:
        """兼容接口：以 (stage, event, data, trace_id, level) 记录审计事件，并返回 trace_id。"""
        from zinfra.base.audit import AuditLevel as InfraAuditLevel

        trace = trace_id or self.generate_trace_id()
        payload: dict[str, object] = {**(data or {}), "trace_id": trace}

        # share.types.AuditLevel 既包含 LOW/MEDIUM/HIGH，也包含 INFO/WARNING/ERROR；统一映射为 infra 日志级别。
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
            # 默认 INFO，避免因级别类型不一致导致审计链路崩溃
            _ = InfraAuditLevel  # keep import for clarity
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
        """兼容接口：记录异常事件并返回 trace_id。"""
        trace = trace_id or self.generate_trace_id()
        context: dict[str, object] = {
            "operation": operation,
            "module": module,
            **(additional_data or {}),
        }
        # 复用 infra 的结构化异常审计（内部会记录 ERROR 级别）
        return self._audit_logger.audit_exception(exception, context=context, trace_id=trace, stage=stage)

    def log_audit(
        self,
        action: AuditAction,
        resource: str,
        user_id: str | None = None,
        level: AuditLevel = AuditLevel.MEDIUM,
        details: dict[str, object] | None = None,
        trace_id: str | None = None,
        **kwargs: object,
    ) -> None:
        """Log audit event."""
        # Convert share.interfaces AuditLevel to zinfra.base AuditLevel if needed
        from zinfra.base.audit import AuditAction as InfraAuditAction, AuditLevel as InfraAuditLevel

        # Map levels
        level_mapping = {
            AuditLevel.LOW: InfraAuditLevel.INFO,
            AuditLevel.MEDIUM: InfraAuditLevel.WARNING,
            AuditLevel.HIGH: InfraAuditLevel.ERROR,
            AuditLevel.CRITICAL: InfraAuditLevel.CRITICAL,
        }

        # Map actions
        action_mapping = {
            AuditAction.CREATE: InfraAuditAction.CREATE,
            AuditAction.READ: InfraAuditAction.READ,
            AuditAction.UPDATE: InfraAuditAction.UPDATE,
            AuditAction.DELETE: InfraAuditAction.DELETE,
            AuditAction.EXECUTE: InfraAuditAction.EXECUTE,
            AuditAction.ACCESS: InfraAuditAction.ACCESS,
        }

        infra_level = level_mapping.get(level, InfraAuditLevel.INFO)
        infra_action = action_mapping.get(action, InfraAuditAction.ACCESS)

        # Merge context, details, and kwargs
        audit_details = {**self._audit_context}
        if details:
            audit_details.update(details)
        if kwargs:
            audit_details.update(kwargs)
        if trace_id:
            audit_details["trace_id"] = trace_id

        self._audit_logger.log(
            action=infra_action,
            resource=resource,
            user_id=user_id,
            level=infra_level,
            details=audit_details,
        )

    def start_audit_session(self, session_id: str, user_id: str | None = None) -> str:
        """Start audit session."""
        trace_id = self.generate_trace_id()
        session_info = {
            "session_id": session_id,
            "user_id": user_id,
            "start_time": datetime.now().isoformat(),
            "trace_id": trace_id,
        }
        self._active_sessions[trace_id] = session_info

        # Log session start
        self.log_audit(
            action=AuditAction.ACCESS,
            resource=f"session:{session_id}",
            user_id=user_id,
            level=AuditLevel.LOW,
            trace_id=trace_id,
            event="session_start",
        )

        return trace_id

    def end_audit_session(self, trace_id: str, status: str = "success") -> None:
        """End audit session."""
        if trace_id in self._active_sessions:
            session_info = self._active_sessions[trace_id]
            session_info["end_time"] = datetime.now().isoformat()
            session_info["status"] = status

            # Log session end
            self.log_audit(
                action=AuditAction.ACCESS,
                resource=f"session:{session_info['session_id']}",
                user_id=session_info.get("user_id"),
                level=AuditLevel.LOW,
                trace_id=trace_id,
                event="session_end",
                status=status,
            )

            # Remove from active sessions
            del self._active_sessions[trace_id]

    def log_performance_audit(
        self, operation: str, duration_ms: float, trace_id: str | None = None, **kwargs: object
    ) -> None:
        """Log performance audit."""
        self.log_audit(
            action=AuditAction.EXECUTE,
            resource=f"performance:{operation}",
            level=AuditLevel.LOW,
            trace_id=trace_id,
            duration_ms=duration_ms,
            event_type="performance",
            **kwargs,
        )

    def log_security_audit(
        self,
        event: str,
        level: AuditLevel,
        user_id: str | None = None,
        ip_address: str | None = None,
        trace_id: str | None = None,
        **kwargs: object,
    ) -> None:
        """Log security audit."""
        audit_details = {"event_type": "security", "security_event": event}
        if ip_address:
            audit_details["ip_address"] = ip_address
        audit_details.update(kwargs)

        self.log_audit(
            action=AuditAction.ACCESS,
            resource=f"security:{event}",
            user_id=user_id,
            level=level,
            trace_id=trace_id,
            details=audit_details,
        )

    def get_audit_context(self) -> dict[str, object]:
        """Get current audit context."""
        return self._audit_context.copy()

    def set_audit_context(self, **kwargs: object) -> None:
        """Set audit context."""
        self._audit_context.update(kwargs)

    def clear_audit_context(self) -> None:
        """Clear audit context."""
        self._audit_context.clear()

    def get_audit_records(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: str | None = None,
        resource: str | None = None,
        action: AuditAction | None = None,
        level: AuditLevel | None = None,
        limit: int = 100,
    ) -> list[dict[str, object]]:
        """Get audit records with filters."""
        # Get records from audit logger
        records = self._audit_logger.get_records()

        # Apply filters
        filtered_records = []
        for record in records:
            # Apply filters
            if user_id and record.user_id != user_id:
                continue
            if resource and record.resource != resource:
                continue
            # Add more filtering logic as needed

            # Convert to dict format
            record_dict = {
                "timestamp": record.timestamp,
                "action": record.action.value
                if hasattr(record.action, "value")
                else str(record.action),
                "resource": record.resource,
                "user_id": record.user_id,
                "level": record.level.value
                if hasattr(record.level, "value")
                else str(record.level),
                "details": record.details or {},
            }
            filtered_records.append(record_dict)

            if len(filtered_records) >= limit:
                break

        return filtered_records

    def clear_audit_records(self) -> None:
        """Clear all audit records."""
        self._audit_logger.clear_records()

    def export_audit_records(self, file_path: str, format: str = "json") -> bool:
        """Export audit records to file."""
        try:
            records = self.get_audit_records(limit=10000)

            if format.lower() == "json":
                import json

                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(records, f, indent=2, ensure_ascii=False)
            else:
                # Default to JSON if format not supported
                import json

                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(records, f, indent=2, ensure_ascii=False)

            return True
        except (OSError, TypeError, ValueError):
            return False

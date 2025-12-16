"""审计服务接口定义

统一的审计记录抽象接口，支持操作追踪和审计日志。
通过接口抽象实现审计功能与具体实现的解耦。

Author: AI Assistant
Date: 2025-01-25
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from share.types import AuditLevel


class AuditAction(Enum):
    """审计操作类型枚举"""
    CREATE = "create"
    READ = "read"
    UPDATE = "update"
    DELETE = "delete"
    EXECUTE = "execute"
    ACCESS = "access"
    EXPORT = "export"
    IMPORT = "import"


class IAuditService(ABC):
    """审计服务接口

    定义统一的审计记录抽象。支持:
    - 操作追踪和记录
    - 唯一标识生成
    - 审计日志管理
    - 合规性检查
    """

    @abstractmethod
    def generate_trace_id(self) -> str:
        """生成唯一的追踪标识

        Returns:
            str: 唯一的追踪ID
        """

    @abstractmethod
    def log_audit(
        self,
        action: AuditAction,
        resource: str,
        level: AuditLevel = AuditLevel.MEDIUM,
        user_id: str | None = None,
        trace_id: str | None = None,
        **kwargs: Any
    ) -> None:
        """记录审计日志

        Args:
            action: 操作类型
            resource: 操作的资源
            level: 审计级别
            user_id: 用户ID（可选）
            trace_id: 追踪ID（可选）
            **kwargs: 额外的审计信息
        """

    @abstractmethod
    def start_audit_session(self, session_id: str, user_id: str | None = None) -> str:
        """开始审计会话

        Args:
            session_id: 会话ID
            user_id: 用户ID（可选）

        Returns:
            str: 审计会话的追踪ID
        """

    @abstractmethod
    def end_audit_session(self, trace_id: str, status: str = "success") -> None:
        """结束审计会话

        Args:
            trace_id: 会话追踪ID
            status: 会话结束状态
        """

    @abstractmethod
    def log_performance_audit(
        self,
        operation: str,
        duration_ms: float,
        trace_id: str | None = None,
        **kwargs: Any
    ) -> None:
        """记录性能审计日志

        Args:
            operation: 操作名称
            duration_ms: 执行时间（毫秒）
            trace_id: 追踪ID（可选）
            **kwargs: 额外的性能信息
        """

    @abstractmethod
    def log_security_audit(
        self,
        event: str,
        level: AuditLevel,
        user_id: str | None = None,
        ip_address: str | None = None,
        trace_id: str | None = None,
        **kwargs: Any
    ) -> None:
        """记录安全审计日志

        Args:
            event: 安全事件
            level: 审计级别
            user_id: 用户ID（可选）
            ip_address: IP地址（可选）
            trace_id: 追踪ID（可选）
            **kwargs: 额外的安全信息
        """

    @abstractmethod
    def get_audit_context(self) -> dict[str, Any]:
        """获取当前审计上下文

        Returns:
            Dict[str, Any]: 审计上下文信息
        """

    @abstractmethod
    def set_audit_context(self, **kwargs: Any) -> None:
        """设置审计上下文

        Args:
            **kwargs: 上下文键值对
        """

    @abstractmethod
    def clear_audit_context(self) -> None:
        """清除审计上下文"""

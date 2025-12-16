"""核心基础字段定义

统一管理系统中最基础的字段类型和数据结构。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4


@dataclass
class BaseEntity:
    """基础实体字段"""
    id: str = field(default_factory=lambda: str(uuid4()))
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class AuditFields:
    """审计字段"""
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    user_id: str | None = None
    operation: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class StatusFields:
    """状态字段"""
    status: str = "active"
    status_message: str | None = None
    last_status_change: datetime = field(default_factory=datetime.now)


@dataclass
class MetricsFields:
    """指标字段"""
    metrics: dict[str, Any] = field(default_factory=dict)
    performance_data: dict[str, float] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

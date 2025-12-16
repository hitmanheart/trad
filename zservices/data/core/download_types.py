"""数据下载核心类型定义

统一的数据类型、结果类型和异常定义.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class DownloadStatus(Enum):
    """下载状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class GapInfo:
    """数据缺口信息"""
    symbol: str
    start_date: datetime | str
    end_date: datetime | str
    gap_days: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class GapAnalysisResult:
    """缺口分析结果"""
    data_type: str
    symbols: list[str]
    gaps: list[GapInfo]
    total_gaps: int
    estimated_time_minutes: float
    estimated_volume_mb: int
    diagnosis: dict[str, Any] = field(default_factory=dict)
    trace_id: str | None = None


@dataclass
class DownloadResult:
    """下载结果"""
    status: DownloadStatus
    data_type: str
    total_symbols: int
    completed_symbols: int
    failed_symbols: list[str] = field(default_factory=list)
    duration_seconds: float | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationReport:
    """验证报告"""
    data_type: str
    is_valid: bool
    total_records: int
    invalid_records: int
    validation_errors: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class DownloadError(Exception):
    """下载错误基类"""
    pass


class GapAnalysisError(DownloadError):
    """缺口分析错误"""
    pass


class DataValidationError(DownloadError):
    """数据验证错误"""
    pass

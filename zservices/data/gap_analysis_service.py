"""
GapAnalysisService - 数据缺口分析服务（对外稳定入口）

说明：
- 保持历史导入路径不变：zservices.data.gap_analysis_service
- 具体实现已拆分到 zservices/data/gap_analysis/ 子包，以降低单文件体积并便于治理
"""

from __future__ import annotations

from typing import Any

from share.types import DataType as GapDataType
from zinfra.base.audit import generate_trace_id
from zinfra.exceptions import BusinessLogicError

from .gap_analysis.audit import audit_logger
from .gap_analysis.defaults import (
    DEFAULT_ESTIMATION_PARAMS,
    DEFAULT_GATE_THRESHOLDS,
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from .gap_analysis.service import GapAnalysisService
from .gap_analysis.types import GateDecision, GapAnalysisResult, GapInfo

import zservices.trading.calendar_service as _calendar_service


def calculate_date_range(
    data_type: Any,
    start_date: str | None = None,
    end_date: str | None = None,
    trace_id: str | None = None,
    service: Any | None = None,
) -> tuple[str, str]:
    """Legacy shim：委托到实例方法，供旧入口/测试 monkeypatch 使用。"""
    if service and hasattr(service, "_calculate_date_range"):
        return service._calculate_date_range(data_type, start_date, end_date, trace_id or generate_trace_id())
    raise BusinessLogicError("calculate_date_range requires service instance")


def get_gap_analysis_service() -> GapAnalysisService:
    """获取缺口分析服务实例

    ✅ 工厂函数会自动初始化并启动服务
    """
    service = GapAnalysisService()
    try:
        if not service.is_initialized:
            service.initialize()
        if not service.is_started:
            service.start()
    except Exception:
        # 如果已经启动过，忽略错误
        pass
    return service


def get_calendar_service() -> _calendar_service.TradingCalendarService:
    """Legacy shim：转发到交易日历服务（供健康检查/测试 monkeypatch 使用）。"""
    return _calendar_service.get_calendar_service()


__all__ = [
    "DEFAULT_ESTIMATION_PARAMS",
    "DEFAULT_GATE_THRESHOLDS",
    "GateDecision",
    "GapDataType",
    "GapAnalysisResult",
    "GapAnalysisService",
    "GapInfo",
    "audit_logger",
    "calculate_date_range",
    "get_calendar_service",
    "get_gap_analysis_service",
    "_clone_default_estimation_params",
    "_clone_default_gate_thresholds",
]

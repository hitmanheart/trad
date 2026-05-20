"""
GapAnalysisService - 数据缺口分析服务（对外稳定入口）
说明：
- 保持历史导入路径不变：zservices.data.gap_analysis_service
- 具体实现已拆分到 zservices/data/gap_analysis/ 子包，以降低单文件体积并便于治理
"""

from __future__ import annotations

from share.types import DataType as GapDataType

from .gap_analysis.audit import audit_logger
from .gap_analysis.defaults import (
    DEFAULT_ESTIMATION_PARAMS,
    DEFAULT_GATE_THRESHOLDS,
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from .gap_analysis.service import GapAnalysisService
from .gap_analysis.types import GateDecision, GapAnalysisResult, GapInfo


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
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        # 如果已经启动过，忽略错误
        pass
    return service


__all__ = [
    "DEFAULT_ESTIMATION_PARAMS",
    "DEFAULT_GATE_THRESHOLDS",
    "GateDecision",
    "GapDataType",
    "GapAnalysisResult",
    "GapAnalysisService",
    "GapInfo",
    "audit_logger",
    "get_gap_analysis_service",
    "_clone_default_estimation_params",
    "_clone_default_gate_thresholds",
]

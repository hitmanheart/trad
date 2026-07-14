"""
GapAnalysisService - 数据缺口分析服务（对外稳定入口）
说明：
- 保持历史导入路径不变：zservices.data.gap_analysis_service
- 具体实现已拆分到 zservices/data/gap_analysis/ 子包，以降低单文件体积并便于治理
"""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock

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

_GAP_ANALYSIS_SERVICE_LOCK = RLock()
_configured_gap_analysis_service_provider: "Callable[[], GapAnalysisService] | None" = None


def configure_gap_analysis_service(provider: Callable[[], GapAnalysisService]) -> None:
    """由组合根注入唯一的 GapAnalysisService provider。"""
    global _configured_gap_analysis_service_provider

    with _GAP_ANALYSIS_SERVICE_LOCK:
        _configured_gap_analysis_service_provider = provider


def clear_configured_gap_analysis_service_for_tests() -> None:
    """仅供测试隔离组合根注入的 gap facade。"""
    global _configured_gap_analysis_service_provider

    with _GAP_ANALYSIS_SERVICE_LOCK:
        _configured_gap_analysis_service_provider = None


def get_gap_analysis_service() -> GapAnalysisService:
    """返回组合根配置的 gap singleton，不在模块内构造或启动服务。"""
    with _GAP_ANALYSIS_SERVICE_LOCK:
        provider = _configured_gap_analysis_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "GapAnalysisService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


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

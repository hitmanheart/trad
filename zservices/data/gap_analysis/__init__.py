"""
文件路径：zservices/data/gap_analysis/__init__.py
文件名：__init__.py
主要职责：gap_analysis 子包对外导出（供 zservices.data.gap_analysis_service 复用）。
"""

from .service import GapAnalysisService
from .types import GateDecision, GapAnalysisResult, GapInfo

__all__ = [
    "GapAnalysisService",
    "GateDecision",
    "GapAnalysisResult",
    "GapInfo",
]

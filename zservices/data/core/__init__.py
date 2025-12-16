"""Core package initialization"""

from zservices.data.core.download_types import (
    DownloadError,
    DownloadResult,
    DownloadStatus,
    GapAnalysisError,
    GapAnalysisResult,
    GapInfo,
    ValidationReport,
)
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

__all__ = [
    "UnifiedDataDownloadCore",
    "DownloadResult",
    "DownloadStatus",
    "DownloadError",
    "GapAnalysisResult",
    "GapAnalysisError",
    "GapInfo",
    "ValidationReport",
]

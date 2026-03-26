"""zservices.data.core 包

注意：
- 该包内模块之间存在较多互相引用（下载核心 ↔ gap analysis ↔ 诊断/可观测性）。
- 为避免导入时触发循环依赖，这里只 re-export 轻量类型；对重模块（如 UnifiedDataDownloadCore）使用 lazy import。
"""

from __future__ import annotations

from typing import Any

from zservices.data.core.download_types import (
    DownloadError,
    DownloadResult,
    DownloadStatus,
    GapAnalysisError,
    GapAnalysisResult,
    GapInfo,
    ValidationReport,
)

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


def __getattr__(name: str) -> Any:  # pragma: no cover
    # Lazy import to avoid circular import at module import time.
    if name == "UnifiedDataDownloadCore":
        from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

        return UnifiedDataDownloadCore
    raise AttributeError(name)

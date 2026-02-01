#!/usr/bin/env python3
"""Data services package (lazy import).

Provides unified data download, operation and management services.
Heavy dependencies are imported lazily to avoid import-time failures
when optional packages are not installed.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "UnifiedDataDownloadService",
    "DataOperationService",
]


def __getattr__(name: str) -> Any:  # PEP 562 lazy attribute access
    if name == "UnifiedDataDownloadService":
        # SSOT: 新下载管线（Core + Extensions）统一入口。
        # 说明：历史上这里曾 re-export 旧实现 data_download_service_impl（已移除）。
        from .unified_download_service import UnifiedDataDownloadService as _download_cls

        return _download_cls
    if name == "DataOperationService":
        from .data_operation_service import DataOperationService as _operation_cls

        return _operation_cls
    raise AttributeError(name)

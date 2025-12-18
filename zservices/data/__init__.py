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
    "get_unified_download_service",
    "DataOperationService",
    "get_data_operation_service",
    "UnifiedDataDownloader",
    "get_unified_downloader",
]


def __getattr__(name: str) -> Any:  # PEP 562 lazy attribute access
    if name == "UnifiedDataDownloadService":
        from .data_download_service_impl import UnifiedDataDownloadService as _C
        return _C
    if name == "DataOperationService":
        from .data_operation_service import DataOperationService as _C
        return _C
    if name == "UnifiedDataDownloader":
        from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader as _C
        return _C
    raise AttributeError(name)


def get_unified_download_service(config: dict[str, Any] | None = None) -> Any:
    from .data_download_service_impl import get_unified_download_service as _f
    return _f(config=config)


def get_data_operation_service(config: dict[str, Any] | None = None) -> Any:
    from .data_operation_service import get_data_operation_service as _f
    return _f(config=config)


def get_unified_downloader(config: dict[str, Any] | None = None) -> Any:
    from .unified_data_downloader_factory import get_unified_downloader as _f
    return _f(config=config)

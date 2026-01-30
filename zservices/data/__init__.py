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
    "get_unified_downloader",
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


def get_unified_download_service(config: dict[str, Any] | None = None) -> Any:
    # Backward-compatible factory: 保留函数名与入参，但实际返回新 SSOT。
    # 旧实现已移除；如需启用扩展能力（async/task_management/...），请直接实例化
    # zservices.data.unified_download_service.UnifiedDataDownloadService 并显式传参。
    from .unified_download_service import UnifiedDataDownloadService

    _ = config  # reserved for backward-compatible call sites
    return UnifiedDataDownloadService()


def get_data_operation_service(config: dict[str, Any] | None = None) -> Any:
    from .data_operation_service import get_data_operation_service as _f

    return _f(config=config)


def get_unified_downloader(config: dict[str, Any] | None = None) -> Any:
    from .unified_data_downloader_factory import get_unified_downloader as _f

    _ = config  # reserved for backward-compatible call sites
    return _f()

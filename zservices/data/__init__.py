#!/usr/bin/env python3
"""Data services package (lazy import).

Provides unified data download, operation and management services.
Heavy dependencies are imported lazily to avoid import-time failures
when optional packages are not installed.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "UnifiedDataDownloadService",
    "DataOperationService",
]

_SERVICE_IMPORT_SPECS = {
    "UnifiedDataDownloadService": (
        ".unified_download_service",
        "UnifiedDataDownloadService",
    ),
    "DataOperationService": (".data_operation_service", "DataOperationService"),
}


def _load_service_class(name: str) -> Any:
    module_name, attr_name = _SERVICE_IMPORT_SPECS[name]
    full_module_name = f"{__name__}.{module_name[1:]}"
    try:
        module = import_module(module_name, __name__)
    except ModuleNotFoundError as exc:
        if exc.name == full_module_name:
            raise ImportError(f"Data service module is unavailable: {full_module_name}") from exc
        raise

    try:
        return getattr(module, attr_name)
    except AttributeError as exc:
        raise ImportError(f"Data service class is unavailable: {full_module_name}.{attr_name}") from exc


def __getattr__(name: str) -> Any:  # PEP 562 lazy attribute access
    if name in _SERVICE_IMPORT_SPECS:
        return _load_service_class(name)
    raise AttributeError(name)

"""Shared resource factories for UI layer."""

from __future__ import annotations

from collections.abc import Callable
from typing import ParamSpec, TypeVar

import streamlit as st

P = ParamSpec("P")
R = TypeVar("R")

_cache_resource = getattr(st, "cache_resource", None) or getattr(st, "cache_data", None)


def _noop_cache_decorator(
    *_args: object,
    **_kwargs: object,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return func(*args, **kwargs)

        def clear() -> None:
            return None

        wrapper.clear = clear
        return wrapper

    return decorator


cache_resource = _cache_resource or _noop_cache_decorator


@cache_resource(show_spinner=False)
def get_di_container() -> object:
    """Return the shared DI container instance."""
    from zinfra.di import get_container

    return get_container()


@cache_resource(show_spinner=False)
def get_unified_config_manager() -> object:
    """Return a shared UnifiedConfigManagerV2 instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("IConfigManager")
    except (ValueError, KeyError):
        # 降级到直接导入
        from config.unified_config_v2 import _unified_config_manager

        return _unified_config_manager


@cache_resource(show_spinner=False)
def get_catalog_service() -> object:
    """Return a shared CatalogService instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("ICatalogService")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zinfra.persistence.catalog_service import CatalogService

        return CatalogService()


@cache_resource(show_spinner=False)
def get_gap_analysis_service() -> object:
    """Return a shared GapAnalysisService instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("IGapAnalysisService")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.data.gap_analysis_service import GapAnalysisService

        return GapAnalysisService()


@cache_resource(show_spinner=False)
def get_catalog_ui_service() -> object:
    """Return a shared CatalogUIDataService instance."""
    from zui.services.catalog_ui_data_service import CatalogUIDataService

    # UI 层 Catalog 展示不依赖缺口分析服务；避免引入较重依赖链路与隐式回退。
    return CatalogUIDataService(get_catalog_service())


@cache_resource(show_spinner=False)
def get_catalog_display() -> object:
    """Return a shared CatalogDataStatusDisplay instance."""
    from zui.components.catalog_data_status_display import CatalogDataStatusDisplay

    return CatalogDataStatusDisplay()


@cache_resource(show_spinner=False)
def get_service_orchestrator() -> object:
    """Return a shared ServiceOrchestrator instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("ISystemStatus")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.governance.service_orchestrator import ServiceOrchestrator
    return ServiceOrchestrator()


@cache_resource(show_spinner=False)
def get_data_status_checker_service() -> object:
    """Return a shared DataStatusChecker instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("IDataStatusChecker")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.monitoring.data_status_checker import DataStatusChecker

        return DataStatusChecker()


@cache_resource(show_spinner=False)
def get_unified_data_downloader() -> object:
    """Return a shared UnifiedDataDownloadService instance via DI container.

    Note: historical name kept for UI backward-compat; callers should treat the
    returned object as the unified download *service* (not the legacy shim).
    """
    container = get_di_container()
    try:
        return container.get("IUnifiedDataDownloadService")
    except (ValueError, KeyError):
        from zservices.data.unified_download_service import UnifiedDataDownloadService

        return UnifiedDataDownloadService()


@cache_resource(show_spinner=False)
def get_refresh_manager() -> object:
    """Return the shared refresh manager from unified web performance architecture."""
    from zinfra.web_performance import get_web_performance_manager

    web_performance_manager = get_web_performance_manager()
    return web_performance_manager.refresh_manager

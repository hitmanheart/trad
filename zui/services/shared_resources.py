"""Shared resource factories for UI layer."""

from __future__ import annotations

import streamlit as st


@st.cache_resource(show_spinner=False)
def get_di_container():
    """Return the shared DI container instance."""
    from zinfra.di import get_container
    return get_container()


@st.cache_resource(show_spinner=False)
def get_unified_config_manager():
    """Return a shared UnifiedConfigManagerV2 instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("IConfigManager")
    except (ValueError, KeyError):
        # 降级到直接导入
        from config.unified_config_v2 import _unified_config_manager
        return _unified_config_manager


@st.cache_resource(show_spinner=False)
def get_catalog_service():
    """Return a shared CatalogService instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("ICatalogService")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zinfra.persistence.catalog_service import CatalogService
        return CatalogService()


@st.cache_resource(show_spinner=False)
def get_gap_analysis_service():
    """Return a shared GapAnalysisService instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("IGapAnalysisService")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.data.gap_analysis_service import GapAnalysisService
        return GapAnalysisService()


@st.cache_resource(show_spinner=False)
def get_catalog_ui_service():
    """Return a shared CatalogUIDataService instance."""
    from zui.services.catalog_ui_data_service import CatalogUIDataService
    return CatalogUIDataService(get_catalog_service(), get_gap_analysis_service())


@st.cache_resource(show_spinner=False)
def get_catalog_display():
    """Return a shared CatalogDataStatusDisplay instance."""
    from zui.components.catalog_data_status_display import CatalogDataStatusDisplay
    return CatalogDataStatusDisplay()


@st.cache_resource(show_spinner=False)
def get_service_orchestrator():
    """Return a shared ServiceOrchestrator instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("ISystemStatus")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.governance.service_orchestrator import ServiceOrchestrator
    return ServiceOrchestrator()


@st.cache_resource(show_spinner=False)
def get_data_status_checker_service():
    """Return a shared DataStatusChecker instance via DI container."""
    container = get_di_container()
    try:
        # 尝试从DI容器获取
        return container.get("IDataStatusChecker")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.utils.data_status_checker import DataStatusChecker
        return DataStatusChecker()


@st.cache_resource(show_spinner=False)
def get_unified_data_downloader():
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


@st.cache_resource(show_spinner=False)
def get_refresh_manager():
    """Return the shared refresh manager from unified web performance architecture."""
    from zinfra.web_performance import get_web_performance_manager
    web_performance_manager = get_web_performance_manager()
    return web_performance_manager.refresh_manager

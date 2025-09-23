"""Shared resource factories for UI layer."""

from __future__ import annotations

import streamlit as st


@st.cache_resource(show_spinner=False)
def get_unified_config_manager():
    """Return a shared UnifiedConfigManager instance."""
    from config.unified_config import UnifiedConfigManager

    return UnifiedConfigManager()


@st.cache_resource(show_spinner=False)
def get_catalog_service():
    """Return a shared CatalogService instance."""
    from infra.persistence.catalog_service import CatalogService

    return CatalogService()


@st.cache_resource(show_spinner=False)
def get_gap_analysis_service():
    """Return a shared GapAnalysisService instance."""
    from core.services.gap_analysis_service import GapAnalysisService

    return GapAnalysisService()


@st.cache_resource(show_spinner=False)
def get_catalog_ui_service():
    """Return a shared CatalogUIDataService instance."""
    from ui.services.catalog_ui_data_service import CatalogUIDataService

    return CatalogUIDataService(get_catalog_service(), get_gap_analysis_service())


@st.cache_resource(show_spinner=False)
def get_catalog_display():
    """Return a shared CatalogDataStatusDisplay instance."""
    from ui.components.catalog_data_status_display import CatalogDataStatusDisplay

    return CatalogDataStatusDisplay()


@st.cache_resource(show_spinner=False)
def get_system_status_service():
    """Return a shared SystemStatus instance."""
    from core.system_status import SystemStatus

    return SystemStatus()


@st.cache_resource(show_spinner=False)
def get_data_status_checker_service():
    """Return a shared DataStatusChecker instance."""
    from ui.utils.data_status_checker import DataStatusChecker

    return DataStatusChecker()


@st.cache_resource(show_spinner=False)
def get_data_download_adapter():
    """Return a shared DataDownloadAdapter instance."""
    from services.data_download_adapter import DataDownloadAdapter

    return DataDownloadAdapter()


@st.cache_resource(show_spinner=False)
def get_unified_data_downloader():
    """Return a shared UnifiedDataDownloader instance."""
    from services.unified_data_downloader import UnifiedDataDownloader

    return UnifiedDataDownloader(config_manager=get_unified_config_manager())


@st.cache_resource(show_spinner=False)
def get_refresh_manager():
    """Return the shared smart refresh manager."""
    from ui.utils.smart_refresh_manager import get_smart_refresh_manager

    return get_smart_refresh_manager()

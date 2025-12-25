#!/usr/bin/env python3
"""Orchestration layer global instance management
Provides data service registration. Global instance management of data orchestrator ensures
consistent orchestration layer components throughout the application.
Note: Migrated to archive implementation
"""

import logging
from typing import Any

# Comment: These imports have been migrated to trad_backup project, please comment out
# from .data_orchestrator import DataOrchestrator
# from .data_service_coordinator import DataServiceCoordinator
# from .data_service_registry import DataServiceRegistry

logger = logging.getLogger(__name__)

# Global instances
data_service_registry = None
data_orchestrator = None
data_service_coordinator = None


def initialize_orchestration_layer() -> dict[str, Any]:
    """Initialize orchestration layer components"""
    return {"status": "Orchestration layer components migrated to trad_backup project"}


def _register_core_services():
    """Register core services"""
    # Register news data download service
    # news_service = NewsDataDownloadService() # Removed, please use new implementation
    # services.news_data_downloader.NewsDataDownloader
    # data_service_registry.register_service("data_download",
    # data_types=news_service.get_supported_data_types(),
    # service_factory=lambda **kwargs: news_service, # Ignore any keyword arguments
    # config={"tools": []})


def cleanup_orchestration_layer():
    """Clean up orchestration layer components"""
    global data_service_registry, data_orchestrator, data_service_coordinator

    # Clean up components
    if data_orchestrator:
        data_orchestrator = None
    if data_service_coordinator:
        data_service_coordinator = None
    if data_service_registry:
        data_service_registry = None


# Auto-initialize on module import
try:
    initialization_result = initialize_orchestration_layer()
except Exception:
    # Don't throw exception, allow application to continue startup
    pass

# Backward compatibility naming removed, archive implementation

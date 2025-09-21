"""
数据访问接口模块

定义数据管理、数据下载、数据加载等核心接口,
提供统一的数据访问抽象.
"""

from .data_catalog_service import IDataCatalogService
from .i_data_download_service import IDataDownloadService
from .i_data_integrity_service import IDataIntegrityService
from .i_data_loader import IDataLoader
from .i_data_loader_factory import IDataLoaderFactory
from .i_data_manager import IDataManager
from .i_data_operation_service import IDataOperationService
from .i_data_orchestration_service import IDataOrchestrationService
from .i_data_orchestrator import IDataOrchestrator
from .i_data_service_coordinator import IDataServiceCoordinator
from .i_data_service_registry import IDataServiceRegistry
from .i_data_validation_framework import IDataValidationFramework
from .i_stock_basic_info_service import IStockBasicInfoService
from .i_unified_data_downloader import IUnifiedDataDownloader

__all__ = [
    "IDataManager",
    "IDataDownloadService",
    "IDataLoader",
    "IDataOperationService",
    "IDataOrchestrationService",
    "IDataOrchestrator",
    "IDataServiceCoordinator",
    "IDataServiceRegistry",
    "IDataCatalogService",
    "IDataIntegrityService",
    "IDataLoaderFactory",
    "IDataValidationFramework",
    "IStockBasicInfoService",
    "IUnifiedDataDownloader",
]

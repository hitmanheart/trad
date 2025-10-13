"""Share层接口模块

定义系统核心抽象接口，实现零依赖的接口层。
所有接口遵循依赖倒置原则，为上层业务提供稳定的抽象。
"""

# 核心服务接口
# 数据管理接口
from .i_cache_manager import CacheLevel, CachePriority, CacheStats, CacheStrategy, ICacheManager
from .i_catalog_service import CatalogEntry, CatalogSnapshot, ICatalogService

# 命令总线接口
from .i_command_bus import ICommandBus

# 数据访问接口
from .i_data_access_facade import IDataAccessFacade
from .i_data_integrity_service import (
    IDataIntegrityService,
    IntegrityIssue,
    IntegrityLevel,
    IntegrityReport,
    IntegrityStatus,
)
from .i_data_manager import IDataManager

# 业务服务接口
from .i_gap_analysis_service import IGapAnalysisService
from .i_indicator_calculator import IIndicatorCalculator
from .i_market_data_provider import (
    DataFrequency,
    IMarketDataProvider,
    MarketDataRequest,
    MarketDataResponse,
    MarketType,
)
from .i_service_container import IServiceContainer
from .i_service_factory import (
    IServiceCreator,
    IServiceFactory,
    IServiceFactoryAdapter,
    IUnifiedServiceFactory,
)
from .i_service_locator import IServiceLocator
from .i_service_registry import IServiceRegistry
from .i_unified_data_download_service import IUnifiedDataDownloadService
from .i_unified_data_manager import IUnifiedDataManager
from .i_validation_cache_manager import (
    CacheScope,
    IValidationCacheManager,
    ValidationCacheEntry,
    ValidationCacheStats,
    ValidationStatus,
)
from .i_validation_framework import (
    IValidationFramework,
    ValidationIssue,
    ValidationLevel,
    ValidationReport,
    ValidationResult,
)

__all__ = [
    # 核心服务接口
    "IServiceContainer",
    "IServiceFactory",
    "IUnifiedServiceFactory",
    "IServiceFactoryAdapter",
    "IServiceCreator",
    "IServiceLocator",
    "IServiceRegistry",
    # 数据访问接口
    "IDataAccessFacade",
    "IDataManager",
    "IUnifiedDataDownloadService",
    "IUnifiedDataManager",
    # 数据管理接口
    "ICacheManager",
    "CacheLevel",
    "CachePriority",
    "CacheStats",
    "CacheStrategy",
    "ICatalogService",
    "CatalogEntry",
    "CatalogSnapshot",
    "IDataIntegrityService",
    "IntegrityLevel",
    "IntegrityStatus",
    "IntegrityIssue",
    "IntegrityReport",
    "IMarketDataProvider",
    "DataFrequency",
    "MarketType",
    "MarketDataRequest",
    "MarketDataResponse",
    "IValidationCacheManager",
    "ValidationStatus",
    "CacheScope",
    "ValidationCacheEntry",
    "ValidationCacheStats",
    "IValidationFramework",
    "ValidationLevel",
    "ValidationResult",
    "ValidationIssue",
    "ValidationReport",
    # 业务服务接口
    "IGapAnalysisService",
    "IIndicatorCalculator",
    # 命令总线接口
    "ICommandBus",
]

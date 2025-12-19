"""Share层接口定义模块

提供零依赖的接口定义，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础接口。
"""

from share.types import DataFrequency, IntegrityLevel, IntegrityStatus, MarketType, ValidationLevel

from .i_audit_service import AuditLevel, IAuditService
from .i_cache_manager import ICacheManager
from .i_catalog_service import CatalogEntry, CatalogSnapshot, ICatalogService
from .i_command_bus import ICommandBus
from .i_config_manager import IConfigManager
from .i_data_access_facade import IDataAccessFacade
from .i_data_integrity_service import IDataIntegrityService, IntegrityIssue, IntegrityReport
from .i_data_manager import IDataManager
from .i_gap_analysis_service import IGapAnalysisService
from .i_indicator_calculator import IIndicatorCalculator
from .i_logger import ILogger
from .i_market_data_provider import IMarketDataProvider, MarketDataRequest, MarketDataResponse
from .i_market_env_judge import IMarketEnvJudge, IMarketEnvJudgeFactory
from .i_model_artifact_store import IModelArtifactStore
from .i_model_evaluator import IModelEvaluator
from .i_news_feature_provider import INewsFeatureProvider
from .i_service_container import IServiceContainer
from .i_service_factory import IServiceFactoryAdapter, IUnifiedServiceFactory
from .i_service_registry import (
    IBacktestService,
    IDataStatusChecker,
    INewsDataDownloader,
    IServiceRegistry,
    IStrategyGenerationService,
    ISystemStatus,
    IUnifiedDataDownloader,
)
from .i_unified_service_registry import IUnifiedServiceRegistry
from .i_unified_data_validation_service import IUnifiedDataValidationService
from .i_validation_cache_manager import (
    CacheScope,
    IValidationCacheManager,
    ValidationCacheEntry,
    ValidationCacheStats,
    ValidationStatus,
)

__all__ = [
    'IAuditService',
    'AuditLevel',
    'ICacheManager',
    'IConfigManager',
    'IDataAccessFacade',
    'ICatalogService',
    'CatalogEntry',
    'CatalogSnapshot',
    'ICommandBus',
    'IDataManager',
    'IDataIntegrityService',
    'IntegrityLevel',
    'IntegrityStatus',
    'DataFrequency',
    'MarketType',
    'IntegrityIssue',
    'IntegrityReport',
    'IGapAnalysisService',
    'IIndicatorCalculator',
    'ILogger',
    'IMarketDataProvider',
    'MarketDataRequest',
    'MarketDataResponse',
    'IMarketEnvJudge',
    'IMarketEnvJudgeFactory',
    'IModelArtifactStore',
    'IModelEvaluator',
    'INewsFeatureProvider',
    'IServiceContainer',
    'IServiceRegistry',
    'IDataStatusChecker',
    'IBacktestService',
    'IUnifiedDataDownloader',
    'IStrategyGenerationService',
    'INewsDataDownloader',
    'ISystemStatus',
    'IServiceFactoryAdapter',
    'IUnifiedServiceFactory',
    'IUnifiedServiceRegistry',
    'IUnifiedDataValidationService',
    'ValidationLevel',
    'CacheScope',
    'ValidationStatus',
    'ValidationCacheEntry',
    'ValidationCacheStats',
    'IValidationCacheManager',
]

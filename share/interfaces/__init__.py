"""Share层接口定义模块

提供零依赖的接口定义，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础接口。
"""

from .i_audit_service import AuditLevel, IAuditService
from .i_cache_manager import ICacheManager
from .i_catalog_service import ICatalogService
from .i_config_manager import IConfigManager
from .i_data_access_facade import IDataAccessFacade
from .i_data_manager import IDataManager
from .i_indicator_calculator import IIndicatorCalculator
from .i_logger import ILogger
from .i_model_artifact_store import IModelArtifactStore
from .i_model_evaluator import IModelEvaluator
from .i_news_feature_provider import INewsFeatureProvider
from .i_service_factory import IUnifiedServiceFactory
from .i_unified_service_registry import IUnifiedServiceRegistry

__all__ = [
    "IAuditService",
    "AuditLevel",
    "ICacheManager",
    "IConfigManager",
    "IDataAccessFacade",
    "ICatalogService",
    "IDataManager",
    "IIndicatorCalculator",
    "ILogger",
    "IModelArtifactStore",
    "IModelEvaluator",
    "INewsFeatureProvider",
    "IUnifiedServiceFactory",
    "IUnifiedServiceRegistry",
]

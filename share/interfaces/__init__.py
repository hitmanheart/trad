"""Share层接口定义模块

提供零依赖的接口定义，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础接口。
"""

from .i_audit_service import AuditLevel, IAuditService
from .i_cache_manager import ICacheManager
from .i_catalog_service import ICatalogService
from .i_config_manager import IConfigManager
from .i_data_manager import IDataManager
from .i_indicator_calculator import IIndicatorCalculator
from .i_logger import ILogger
from .i_service_factory import IUnifiedServiceFactory
from .i_unified_service_registry import IUnifiedServiceRegistry

__all__ = [
    "IAuditService",
    "AuditLevel",
    "ICacheManager",
    "IConfigManager",
    "ICatalogService",
    "IDataManager",
    "IIndicatorCalculator",
    "ILogger",
    "IUnifiedServiceFactory",
    "IUnifiedServiceRegistry",
]

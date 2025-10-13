"""Persistence Layer - 持久化层

提供统一的数据持久化接口和实现，包括:
- 数据管理器工厂
- 数据加载器工厂
- 统一数据管理器
- 数据持久化服务
"""

from .data_loader_factory import DataLoaderFactory
from .data_loader_impl import DataLoaderImpl
from .enhanced_data_manager_impl import EnhancedDataManagerImpl
from .orchestration_globals import (
    data_orchestrator,
    data_service_coordinator,
    data_service_registry,
)
from .unified_data_manager import UnifiedDataManager
from .unified_data_manager_factory import (
    UnifiedDataManagerFactory,
    get_unified_data_manager_factory,
    reset_unified_data_manager_factory,
)

__all__ = [
    "DataLoaderFactory",
    "DataLoaderImpl",
    "EnhancedDataManagerImpl",
    "UnifiedDataManager",
    "UnifiedDataManagerFactory",
    "data_orchestrator",
    "data_service_coordinator",
    "data_service_registry",
    "get_unified_data_manager_factory",
    "reset_unified_data_manager_factory",
]

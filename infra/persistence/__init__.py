#!/usr/bin/env python3
"""
基础设施层 - 持久化实现

提供数据存储、缓存、数据访问等持久化服务的具体实现.
"""

# 核心数据服务
# 缓存管理
from .cache_strategy_manager import CacheStrategyManager
from .catalog_refresh_service import CatalogRefreshService

# 目录服务
from .catalog_service import CatalogService

# 数据管理
from .data_consistency_manager import DataConsistencyManager
from .data_integrity_service import DataIntegrityService
from .data_loader_impl import DataLoaderImpl

# 注释:这些实现已迁移到trad_backup权威版本
# from .data_orchestrator import DataOrchestrator
# from .data_service_coordinator import DataServiceCoordinator
# from .data_service_registry import DataServiceRegistry
# 数据类型和结构
from .data_types import *  # noqa: F403
from .data_validation_framework import DataValidationFramework
from .enhanced_data_manager_impl import EnhancedDataManagerImpl
from .event_aware_cache_manager import EventAwareCacheManager
from .event_aware_unified_cache_manager import EventAwareUnifiedCacheManager

# 市场数据
from .market_data_provider import MarketDataProvider
from .orchestration_globals import *  # noqa: F403
from .structures import *  # noqa: F403
from .unified_data_access_service import UnifiedDataAccessService

__all__ = [
    # 核心数据服务
    # "DataServiceCoordinator",  # 已迁移到trad_backup权威版本
    # "DataServiceRegistry",  # 已迁移到trad_backup权威版本
    "DataIntegrityService",
    "DataLoaderImpl",
    # "DataOrchestrator",  # 已迁移到trad_backup权威版本
    # 缓存管理
    "CacheStrategyManager",
    "EventAwareCacheManager",
    "EventAwareUnifiedCacheManager",
    # 目录服务
    "CatalogService",
    "CatalogRefreshService",
    # 数据管理
    "DataConsistencyManager",
    "DataValidationFramework",
    "EnhancedDataManagerImpl",
    "UnifiedDataAccessService",
    # 市场数据
    "MarketDataProvider",
]

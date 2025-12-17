"""Persistence Layer - 持久化层

提供统一的数据持久化接口和实现，包括:
- 数据管理器工厂
- 数据加载器工厂
- 统一数据管理器
- 数据持久化服务
"""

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


def __getattr__(name: str):  # pragma: no cover
    """惰性导出，避免 import-time 循环依赖。"""
    if name == "DataLoaderFactory":
        from .data_loader_factory import DataLoaderFactory

        return DataLoaderFactory
    if name == "DataLoaderImpl":
        from .data_loader_impl import DataLoaderImpl

        return DataLoaderImpl
    if name == "EnhancedDataManagerImpl":
        from .enhanced_data_manager_impl import EnhancedDataManagerImpl

        return EnhancedDataManagerImpl
    if name == "UnifiedDataManager":
        from .unified_data_manager import UnifiedDataManager

        return UnifiedDataManager
    if name == "UnifiedDataManagerFactory":
        from .unified_data_manager_factory import UnifiedDataManagerFactory

        return UnifiedDataManagerFactory
    if name == "get_unified_data_manager_factory":
        from .unified_data_manager_factory import get_unified_data_manager_factory

        return get_unified_data_manager_factory
    if name == "reset_unified_data_manager_factory":
        from .unified_data_manager_factory import reset_unified_data_manager_factory

        return reset_unified_data_manager_factory
    if name in {"data_orchestrator", "data_service_coordinator", "data_service_registry"}:
        from .orchestration_globals import (
            data_orchestrator,
            data_service_coordinator,
            data_service_registry,
        )

        return {
            "data_orchestrator": data_orchestrator,
            "data_service_coordinator": data_service_coordinator,
            "data_service_registry": data_service_registry,
        }[name]
    raise AttributeError(name)

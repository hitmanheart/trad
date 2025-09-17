"""数据层实现包

包含数据管理器、数据加载器等核心数据组件的接口实现。
基于依赖注入和接口抽象，实现松耦合的数据访问层。
"""

from .data_loader_impl import DataLoaderImpl
from .data_service_coordinator_adapter import DataServiceCoordinatorAdapter
from .data_service_registry import DataServiceRegistry
from .enhanced_data_manager_impl import EnhancedDataManagerImpl
from .orchestration_globals import (
    cleanup_orchestration_layer,
    data_orchestrator,
    data_service_coordinator,
    data_service_coordinator_adapter,
    data_service_registry,
    get_orchestration_status,
    initialize_orchestration_layer,
)

__all__ = [
    "EnhancedDataManagerImpl",
    "DataLoaderImpl",
    "DataServiceRegistry",
    "data_service_registry",
    "data_orchestrator",
    "DataServiceCoordinatorAdapter",
    "data_service_coordinator_adapter",
    "data_service_coordinator",
    "initialize_orchestration_layer",
    "get_orchestration_status",
    "cleanup_orchestration_layer",
]

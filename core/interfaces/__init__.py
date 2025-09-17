"""核心接口定义包

本包定义了系统核心组件的抽象接口，建立清晰的依赖边界：
- 数据管理接口 (IDataManager)
- 技术指标接口 (IIndicatorCalculator)
- 缓存接口 (ICacheManager)
- 依赖注入接口 (IDependencyContainer)
- 数据下载服务接口 (IDataDownloadService)
- 数据操作服务接口 (IDataOperationService)
- 缺口分析服务接口 (IGapAnalysisService)
- 数据编排服务接口 (IDataOrchestrationService)

通过接口抽象实现依赖反转，消除循环依赖问题。
"""

from .i_cache_manager import ICacheManager
from .i_command_bus import Command, CommandHandler, ICommandBus
from .i_config_manager import IConfigManager
from .i_data_download_service import DataTypeEnum, DownloadMode, IDataDownloadService
from .i_data_integrity_service import (
    IDataIntegrityService,
    IntegrityIssue,
    IntegrityLevel,
    IntegrityReport,
)
from .i_data_manager import IDataManager
from .i_data_operation_service import IDataOperationService, OperationType, TaskStatus
from .i_data_orchestration_service import (
    ExecutionStatus,
    IDataOrchestrationService,
    OrchestrationMode,
    OrchestrationResult,
    OrchestrationStep,
)
from .i_data_orchestrator import (
    IDataCoverageService,
    IDataDownloadService as IDataDownloadServiceProtocol,
    IDataGapAnalysisService,
    IDataOrchestrator,
    IDataService,
    IDataValidationService,
)
from .i_data_service_coordinator import IDataServiceCoordinator
from .i_data_service_registry import (
    IDataServiceRegistry,
    ServiceLifecycleState,
    ServiceRegistrationInfo,
)
from .i_data_validation_framework import IDataValidationFramework
from .i_dependency_container import IDependencyContainer
from .i_gap_analysis_service import (
    GapAnalysisResult,
    GapDataType,
    GapInfo,
    GateDecision,
    IGapAnalysisService,
)
from .i_indicator_calculator import IIndicatorCalculator
from .i_news_data_service import INewsDataService, NewsType, TaskStatus
from .i_service_adapter import IServiceAdapter, ServiceHealthStatus, ServiceLifecycleState
from .i_strategy_service import IStrategyService, StrategyType
from .i_unified_data_downloader import IUnifiedDataDownloader

__all__ = [
    "IDataManager",
    "IIndicatorCalculator",
    "ICacheManager",
    "IDependencyContainer",
    "IConfigManager",
    "ICommandBus",
    "Command",
    "CommandHandler",
    "IDataDownloadService",
    "DownloadMode",
    "DataTypeEnum",
    "IDataOperationService",
    "OperationType",
    "TaskStatus",
    "IGapAnalysisService",
    "GateDecision",
    "GapDataType",
    "GapInfo",
    "GapAnalysisResult",
    "IDataOrchestrationService",
    "OrchestrationMode",
    "ExecutionStatus",
    "OrchestrationStep",
    "OrchestrationResult",
    "IUnifiedDataDownloader",
    "IDataIntegrityService",
    "IntegrityLevel",
    "IntegrityIssue",
    "IntegrityReport",
    "IDataValidationFramework",
    "IStrategyService",
    "StrategyType",
    "IDataServiceCoordinator",
    "INewsDataService",
    "NewsType",
    "IDataOrchestrator",
    "IDataService",
    "IDataDownloadServiceProtocol",
    "IDataValidationService",
    "IDataGapAnalysisService",
    "IDataCoverageService",
    "IDataServiceRegistry",
    "ServiceLifecycleState",
    "ServiceRegistrationInfo",
    "IServiceAdapter",
    "ServiceHealthStatus",
    "ServiceLifecycleState",
    "TaskStatus",
]

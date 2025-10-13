"""Contracts package initialization

This package contains all contract definitions for the system.
"""

# 显式导入所有契约符号，避免F403错误
from .coverage_analysis_config import (
    CoverageAnalysisConfig,
    CoverageAnalysisConfigTemplates,
)
from .coverage_analysis_contract import (
    AccurateCoverageAnalysisInterface,
    AccurateDataTypeCoverage,
    AccurateSymbolCoverage,
    CalendarServiceUnavailableError,
    CoverageAccuracy,
    CoverageAnalysisError,
    CoverageAnalysisTimeoutError,
    CoverageRange,
    DataBaselineUnavailableError,
    DateRange,
    GapInfo,
    InvalidParameterError,
    LegacyCoverageFormat,
)
from .data_management_components_contract import (
    ComponentError,
    ComponentFactory,
    ComponentInitializationError,
    ComponentInitParams,
    ComponentRenderError,
    DataManagementComponent,
    DataManagementPageContract,
    DataOperationsComponentContract,
    DataOverviewComponentContract,
    DataStatisticsComponentContract,
    RenderContext,
    validate_component_contract,
    validate_render_context,
)
from .data_operation_service_contract import (
    IO_MATRIX,
    AnalysisSummary,
    DownloadSummary,
    IOAlignmentMatrix,
    UnifiedDownloadInput,
    UnifiedDownloadOutput,
    build_default_input,
)
from .data_persistence_contract import (
    DataIntegrityConfig,
    DataIntegrityError,
    DataIntegrityServiceContract,
    DataLoaderConfig,
    DataLoaderContract,
    DataLoadError,
    DataLoadResult,
    DataManagerConfig,
    DataManagerContract,
    DataOrchestratorContract,
    DataPersistenceError,
    DataPersistenceIOMatrix,
    DataServiceFactoryContract,
    DataServiceRegistryContract,
    DataValidationError,
    DataValidationResult,
    validate_data_loader_contract,
    validate_data_manager_contract,
    validate_integrity_service_contract,
)
from .evaluation_contracts import (
    EvaluationConfig,
    EvaluationInput,
    EvaluationMode,
    EvaluationOutput,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
    MetricType,
    NoveltyMetrics,
)
from .evaluation_mode_interface_contract import (
    EVALUATION_MODE_CONTRACTS,
    EVALUATOR_MODE_COMPATIBILITY,
    STRING_TO_ENUM_MAPPING,
    EvaluationModeContract,
    EvaluationModeSupport,
    convert_string_to_enum,
    get_mode_contract,
    validate_evaluator_mode_support,
)
from .evolution_monitoring_contracts import (
    EVOLUTION_DATA_MAPPING,
    EVOLUTION_MONITOR_IO_MATRIX,
    EVOLUTION_VISUALIZATION_CONFIGS,
    EvolutionDataAdapterProtocol,
    EvolutionGenerationRecord,
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionTribeKPI,
    EvolutionVisualizationRequest,
    EvolutionVisualizationResponse,
    EvolutionVisualizationType,
)
from .progress_renderer_contract import (
    PROGRESS_RENDERER_IO_MATRIX,
    ProgressInfo,
    ProgressRendererContract,
)
from .reward_function_contracts import (
    IRewardFunction,
    IRewardFunctionRegistry,
    RewardCalculationContext,
    RewardFunctionCallable,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)
from .rl_environment_contracts import (
    EnhancedRLModelConfig,
    RLAlgorithmType,
    RLEnvironmentConfig,
    RLEnvironmentType,
    RLModelConfig,
    RLTrainingConfig,
)
from .rl_evaluation_contracts import EnhancedIndividualConfig, RLEvaluationConfig
from .symbol_service_contracts import (
    IUnifiedSymbolService,
    SymbolResult,
    SymbolServiceConfig,
    SymbolSource,
    SymbolType,
)
from .training_orchestrator_schema import (
    IOAlignment,
    LegacyTrainingParams,
    TrainingOrchestratorConfig,
    TrainingOrchestratorInterface,
    TrainingTaskConfig,
    TrainingTaskPriority,
    TrainingTaskResult,
    TrainingTaskStatus,
    TrainingTaskType,
)
from .ui_components import (
    ComponentMetadata,
    ComponentRegistry,
    ComponentStatus,
    ExtendedPageFactory,
    RenderFunction,
    ServiceRegistry,
    SubPageComponent,
)
from .unified_evaluator_schema import (
    FIELD_TO_METRIC_TYPE,
    IO_ALIGNMENT_MATRIX,
    METRIC_TYPE_FIELD_MAP,
    PERFORMANCE_METRIC_FIELDS,
    IEvaluator,
    PerformanceMetrics,
)

# 定义__all__列表，明确导出符号
__all__ = [
    # coverage_analysis_contract
    "CoverageAccuracy", "DateRange", "CoverageRange", "GapInfo",
    "AccurateSymbolCoverage", "AccurateDataTypeCoverage",
    "AccurateCoverageAnalysisInterface", "CoverageAnalysisError",
    "InvalidParameterError", "DataBaselineUnavailableError",
    "CalendarServiceUnavailableError", "CoverageAnalysisTimeoutError",
    "LegacyCoverageFormat", "CoverageAnalysisConfig",
    "CoverageAnalysisConfigTemplates",

    # evaluation_contracts
    "EvaluatorType", "EvaluationMode", "MetricType",
    "NoveltyMetrics", "EvaluationConfig", "EvaluationResult",
    "EvaluationRequest", "EvaluationResponse", "EvaluationInput",
    "EvaluationOutput",

    # evaluation_mode_interface_contract
    "EvaluationModeSupport", "EvaluationModeContract",
    "EVALUATION_MODE_CONTRACTS", "EVALUATOR_MODE_COMPATIBILITY",
    "STRING_TO_ENUM_MAPPING", "convert_string_to_enum",
    "get_mode_contract", "validate_evaluator_mode_support",

    # Evolution monitoring contracts
    "EvolutionVisualizationType", "EvolutionTimeRange",
    "EvolutionGenerationRecord", "EvolutionTribeKPI", "EvolutionSummaryStats",
    "EvolutionVisualizationRequest", "EvolutionVisualizationResponse",
    "EvolutionDataAdapterProtocol", "EVOLUTION_MONITOR_IO_MATRIX",
    "EVOLUTION_DATA_MAPPING", "EVOLUTION_VISUALIZATION_CONFIGS",

    # progress_renderer_contract
    "ProgressInfo", "ProgressRendererContract",
    "PROGRESS_RENDERER_IO_MATRIX",

    # Reward function contracts
    "RewardFunctionType", "RewardFunctionConfig",
    "RewardResult", "RewardCalculationContext",
    "IRewardFunction", "IRewardFunctionRegistry", "RewardFunctionCallable",

    # rl_environment_contracts
    "RLEnvironmentType", "RLAlgorithmType",
    "RLEnvironmentConfig", "RLModelConfig",
    "EnhancedRLModelConfig", "RLTrainingConfig",

    # rl_evaluation_contracts
    "RLEvaluationConfig", "EnhancedIndividualConfig",

    # data_management_components_contract
    "RenderContext", "ComponentInitParams",
    "DataManagementComponent", "DataOverviewComponentContract",
    "DataOperationsComponentContract", "DataStatisticsComponentContract",
    "DataManagementPageContract", "ComponentFactory",
    "ComponentError", "ComponentInitializationError",
    "ComponentRenderError", "validate_component_contract",
    "validate_render_context",

    # data_operation_service_contract
    "UnifiedDownloadInput", "AnalysisSummary",
    "DownloadSummary", "UnifiedDownloadOutput",
    "IOAlignmentMatrix", "IO_MATRIX", "build_default_input",

    # data_persistence_contract
    "DataLoaderConfig", "DataManagerConfig", "DataIntegrityConfig",
    "DataValidationResult", "DataLoadResult",
    "DataLoaderContract", "DataManagerContract",
    "DataIntegrityServiceContract", "DataServiceFactoryContract",
    "DataServiceRegistryContract", "DataOrchestratorContract",
    "DataPersistenceIOMatrix", "DataPersistenceError",
    "DataLoadError", "DataValidationError", "DataIntegrityError",
    "validate_data_loader_contract", "validate_data_manager_contract",
    "validate_integrity_service_contract",

    # symbol_service_contracts
    "SymbolType", "SymbolSource", "SymbolServiceConfig",
    "SymbolResult", "IUnifiedSymbolService",

    # training_orchestrator_schema
    "TrainingTaskType", "TrainingTaskStatus", "TrainingTaskPriority",
    "TrainingTaskConfig", "TrainingTaskResult", "TrainingOrchestratorConfig",
    "LegacyTrainingParams", "TrainingOrchestratorInterface", "IOAlignment",

    # ui_components
    "ComponentStatus", "ComponentMetadata",
    "SubPageComponent", "ExtendedPageFactory", "ComponentRegistry",
    "ServiceRegistry", "RenderFunction",

    # unified_evaluator_schema
    "METRIC_TYPE_FIELD_MAP", "PERFORMANCE_METRIC_FIELDS", "FIELD_TO_METRIC_TYPE",
    "PerformanceMetrics", "IEvaluator",
    "IO_ALIGNMENT_MATRIX",
]

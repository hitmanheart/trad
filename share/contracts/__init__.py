"""
文件路径：share/contracts/__init__.py
文件名：__init__.py
文件职责：作为 share.contracts 共享契约层包入口，集中暴露跨模块契约并说明契约层边界。

共享契约层 (Shared Contracts Layer)
设计原则：
1. 契约定义的单一真实来源 (SSOT)
2. 跨模块接口标准化
3. 类型安全与运行时验证
4. 向后兼容性保证

契约分类：
- 数据契约：数据结构与验证规则
- 服务契约：服务接口与行为约定
- 评估契约：评估器与指标定义
- 训练契约：训练流程与配置
- 环境契约：RL环境与奖励函数
- UI契约：界面组件与交互
"""

from __future__ import annotations

from share.types.training_types import TrainingMode

from .distribution_risk_contracts import (
    DistributionPlanAdjustment,
    DistributionRiskFact,
)
from .evaluation_contracts import (
    EnhancedIndividualConfig,
    EvaluationConfig,
    EvaluationResult,
    RLEvaluationConfig,
)
from .evaluation_enums import EvaluationMode, EvaluatorType, MetricType
from .evolution_monitoring_contracts import EvolutionSummaryStats, EvolutionTimeRange
from .market_env_contracts import (
    D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES,
    D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES,
    D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES,
    MARKET_ENV_PROBABILITY_LABEL_ORDER,
    MARKET_ENV_PROBE_FEATURE_NAMES,
    IndexDataContract,
    MarketEnvJudgeOutputContract,
    build_market_env_probability_observation_features,
    get_market_env_probe_feature_names,
)
from .model_version_contracts import (
    DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION,
    DISTRIBUTION_RISK_FACT_SCHEMA_VERSION,
    HELD_ACTION_RL_ALLOWED_RESEARCH_MODE,
    HELD_ACTION_RL_DIRECT_SOURCE_KEYS,
    HELD_ACTION_RL_FEEDBACK_POLICY_ID,
    HELD_ACTION_RL_FORBIDDEN_SURFACES,
    HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
    MARKET_ENV_FEATURE_PROFILE_VERSION,
    MARKET_ENV_MANIFEST_SCHEMA_VERSION,
    MARKET_ENV_MODEL_FAMILY_VERSION,
    RL_OBSERVATION_SCHEMA_VERSION_BASE,
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_LEGACY,
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW,
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
    SECTOR_ENV_CALIBRATION_VERSION,
    SECTOR_ENV_MANIFEST_SCHEMA_VERSION,
    SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
    STOCK_SELECTION_QUALITY_SCHEMA_VERSION,
    STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
    STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
    STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
    get_held_action_rl_feedback_policy_contract,
    get_held_action_shadow_supervised_version_contract,
    get_market_env_version_contract,
    get_model_version_registry,
    get_rl_observation_version_contract,
    get_sector_env_version_contract,
    get_stock_selection_lgbm_version_contract,
    get_stock_selection_supervised_version_contract,
    get_style_fit_shadow_supervised_version_contract,
    validate_held_action_rl_feedback_request,
)
from .reward_function_contracts import RewardFunctionConfig, RewardFunctionType
from .rl_environment_contracts import (
    EnhancedRLModelConfig,
    RLAlgorithmType,
    RLEnvironmentConfig,
    RLEnvironmentType,
)
from .stock_selection_feature_supply_registry import (
    StockSelectionFeatureSupplySpec,
    get_stock_selection_feature_supply_registry,
    get_stock_selection_feature_supply_specs,
    get_stock_selection_feature_supply_summary,
    get_stock_selection_formal_coverage_gate_feature_names,
)
from .stock_selection_quality_contracts import (
    CandidatePoolStats,
    DecileSpreadSummary,
    FeatureGroupICSummary,
    HorizonICSummary,
    StockSelectionQualitySnapshot,
    TopKQualitySummary,
    TraderQualitySnapshot,
)
from .symbol_service_contracts import SymbolServiceConfig, SymbolSource
from .trading_signal_contracts import (
    MarketSnapshot,
    MarketSnapshotRow,
    MarketSnapshotValue,
    OrderRequest,
    OrderSide,
    Signal,
)
from .training_contracts import EvaluationMetrics, TrainingAlgorithm, TrainingConfig, TrainingResult
from .ui_components import ComponentStatus, ExtendedPageFactory, RenderContext, SubPageComponent
from .unified_evaluator_schema import IEvaluator, PerformanceMetrics

__all__ = [
    # 数据契约
    "D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES",
    "D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES",
    "D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES",
    "D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES",
    "D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES",
    "D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES",
    "D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES",
    "IndexDataContract",
    "MarketEnvJudgeOutputContract",
    "DistributionRiskFact",
    "DistributionPlanAdjustment",
    "MARKET_ENV_PROBABILITY_LABEL_ORDER",
    "MARKET_ENV_PROBE_FEATURE_NAMES",
    "build_market_env_probability_observation_features",
    "get_market_env_probe_feature_names",
    "DISTRIBUTION_RISK_FACT_SCHEMA_VERSION",
    "DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION",
    "STOCK_SELECTION_LGBM_DESIGN_VERSION",
    "STOCK_SELECTION_LGBM_FEATURE_SET_VERSION",
    "STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION",
    "STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID",
    "STOCK_SELECTION_QUALITY_SCHEMA_VERSION",
    "STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS",
    "STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS",
    "STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN",
    "STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX",
    "STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED",
    "STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE",
    "STOCK_SELECTION_SUPERVISED_DESIGN_VERSION",
    "STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION",
    "STOCK_SELECTION_SUPERVISED_LABEL_VERSION",
    "STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION",
    "STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION",
    "STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION",
    "HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION",
    "HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION",
    "HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION",
    "HELD_ACTION_RL_FEEDBACK_POLICY_ID",
    "HELD_ACTION_RL_ALLOWED_RESEARCH_MODE",
    "HELD_ACTION_RL_FORBIDDEN_SURFACES",
    "HELD_ACTION_RL_DIRECT_SOURCE_KEYS",
    "CandidatePoolStats",
    "HorizonICSummary",
    "DecileSpreadSummary",
    "TopKQualitySummary",
    "FeatureGroupICSummary",
    "TraderQualitySnapshot",
    "StockSelectionQualitySnapshot",
    "RL_OBSERVATION_SCHEMA_VERSION_LEGACY",
    "RL_OBSERVATION_SCHEMA_VERSION_BASE",
    "RL_OBSERVATION_SCHEMA_VERSION_FORMAL",
    "RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS",
    "RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH",
    "RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW",
    "RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR",
    "RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE",
    "RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4",
    "MARKET_ENV_MODEL_FAMILY_VERSION",
    "MARKET_ENV_FEATURE_PROFILE_VERSION",
    "MARKET_ENV_MANIFEST_SCHEMA_VERSION",
    "SECTOR_ENV_CALIBRATION_VERSION",
    "SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION",
    "SECTOR_ENV_MANIFEST_SCHEMA_VERSION",
    "get_stock_selection_lgbm_version_contract",
    "get_stock_selection_supervised_version_contract",
    "get_style_fit_shadow_supervised_version_contract",
    "get_held_action_shadow_supervised_version_contract",
    "get_held_action_rl_feedback_policy_contract",
    "validate_held_action_rl_feedback_request",
    "get_rl_observation_version_contract",
    "get_market_env_version_contract",
    "get_sector_env_version_contract",
    "get_model_version_registry",
    "StockSelectionFeatureSupplySpec",
    "get_stock_selection_formal_coverage_gate_feature_names",
    "get_stock_selection_feature_supply_specs",
    "get_stock_selection_feature_supply_registry",
    "get_stock_selection_feature_supply_summary",
    # 评估契约
    "EvaluationConfig",
    "EvaluationResult",
    "EvaluationMode",
    "EvaluatorType",
    "MetricType",
    "PerformanceMetrics",
    "IEvaluator",
    # 训练契约
    "TrainingConfig",
    "TrainingResult",
    "TrainingAlgorithm",
    "TrainingMode",
    "EvaluationMetrics",
    # RL契约
    "RLEnvironmentConfig",
    "RLEnvironmentType",
    "RLAlgorithmType",
    "EnhancedRLModelConfig",
    "RLEvaluationConfig",
    "EnhancedIndividualConfig",
    "RewardFunctionConfig",
    "RewardFunctionType",
    # 监控契约
    "EvolutionSummaryStats",
    "EvolutionTimeRange",
    "STOCK_WEIGHT_RULES",
    "POSITION_RULES",
    # UI契约
    "RenderContext",
    "SubPageComponent",
    "ExtendedPageFactory",
    "ComponentStatus",
    # Symbol契约
    "SymbolServiceConfig",
    "SymbolSource",
    # 交易信号转订单契约
    "MarketSnapshot",
    "MarketSnapshotRow",
    "MarketSnapshotValue",
    "OrderRequest",
    "OrderSide",
    "Signal",
]

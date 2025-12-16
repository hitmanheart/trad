"""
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

# 数据相关契约
from .coverage_analysis_config import *
from .coverage_analysis_contract import *
from .data_management_components_contract import *
from .data_operation_service_contract import *
from .data_persistence_contract import *

# 评估相关契约
from .evaluation_contracts import *
from .evaluation_mode_interface_contract import *

# 监控与分析契约
from .evolution_monitoring_contracts import *
from .fund_behavior_analysis_contract import *
from .market_env_contracts import *
from .opponent_analyzer_contract import *
from .progress_renderer_contract import *

# 工具契约
from .refactor_contracts import *
from .reward_function_contracts import *

# RL相关契约
from .rl_environment_contracts import *
from .rl_evaluation_contracts import *
from .symbol_service_contracts import *

# 训练相关契约
from .training_contracts import *
from .training_orchestrator_schema import *

# UI相关契约
from .ui_components import *
from .unified_evaluator_schema import *

__all__ = [
    # 数据契约
    "IndexDataContract", "ConceptDataContract", "MarketEnvJudgeOutputContract",

    # 评估契约
    "EvaluationConfig", "EvaluationResult", "EvaluationMode", "EvaluatorType",
    "MetricType", "PerformanceMetrics", "IEvaluator",

    # 训练契约
    "TrainingConfig", "TrainingResult", "TrainingAlgorithm", "TrainingMode",
    "EvaluationMetrics", "TrainingOrchestrator", "TrainingOrchestratorConfig",

    # RL契约
    "RLEnvironmentConfig", "RLEnvironmentType", "RLAlgorithmType",
    "EnhancedRLModelConfig", "RLEvaluationConfig", "EnhancedIndividualConfig",
    "RewardFunctionConfig", "RewardFunctionType", "RewardCalculationMode",

    # 监控契约
    "EvolutionSummaryStats", "EvolutionTimeRange", "CoverageAnalysisConfig",
    "CoverageAnalysisContract", "FundBehaviorAnalysisContract",
    "OpponentAnalyzerContract", "STOCK_WEIGHT_RULES", "POSITION_RULES",

    # UI契约
    "RenderContext", "SubPageComponent", "ExtendedPageFactory",
    "ComponentStatus", "ProgressInfo",

    # 工具契约
    "RefactorContract", "SymbolServiceConfig", "SymbolSource"
]

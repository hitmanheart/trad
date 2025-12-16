"""评估算法模块

提供各种评估算法和工具，包括：
- 强化学习模型管理
- 奖励机制
- 反馈分析
- 模型比较
- 动态参数调整
- 优化循环
- 交易员评估
"""

# 导出契约接口
from share.contracts.reward_function_contracts import (
    IRewardFunction,
    IRewardFunctionRegistry,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)

from .enhanced_reward_mechanism import EnhancedRewardMechanism
from .reward_factory import RewardFunctionFactory

# 奖励函数抽象基类
from .reward_functions import (
    BaseRewardFunction,
    MaxDrawdownPenalty,
    ProfitFactorReward,
    RiskAdjustedReturnReward,
    SharpeRatioReward,
    TraderTypeSpecificReward,
    VolatilityPenaltyReward,
    WinRateReward,
)
from .reward_registry import RewardFunctionRegistry
from .ssot_evaluator import SSOTEvaluator

__all__ = [
    "BaseRewardFunction",
    "DynamicParameterAdjuster",
    "EnhancedRewardMechanism",
    "FeedbackAnalyzer",
    "IRewardFunction",
    "IRewardFunctionRegistry",
    "MaxDrawdownPenalty",
    "ModelComparator",
    "OptimizationLoop",
    "ProfitFactorReward",
    "RLEnvironmentFactory",
    "RLFeatureExtractor",
    "RLModelManager",
    "RewardCalculationContext",
    "RewardFunctionConfig",
    "RewardFunctionFactory",
    "RewardFunctionRegistry",
    "RewardFunctionType",
    "RewardResult",
    "RiskAdjustedReturnReward",
    "SSOTEvaluator",
    "SharpeRatioReward",
    "TraderEvaluator",
    "TraderTypeSpecificReward",
    "VolatilityPenaltyReward",
    "WinRateReward",
]

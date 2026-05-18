"""SSOT-Evaluation 统一评估库

该包提供了统一的评估接口, 用于评估策略、模型和交易员的性能.
实现了SSOT (Single Source of Truth) 规范, 确保评估结果的一致性和可比性.

新增奖励函数抽象层，为不同交易者类型提供可配置的奖励函数。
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
from .fitness_policy import FitnessPolicyConfig, FitnessScoreResult, compute_trading_fitness
from .reward_factory import RewardFunctionFactory

# 奖励函数抽象层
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
    # 原有接口
    "SSOTEvaluator",
    # Fitness policy (B-line)
    "FitnessPolicyConfig",
    "FitnessScoreResult",
    "compute_trading_fitness",
    # 奖励函数实现
    "BaseRewardFunction",
    "SharpeRatioReward",
    "MaxDrawdownPenalty",
    "RiskAdjustedReturnReward",
    "ProfitFactorReward",
    "WinRateReward",
    "VolatilityPenaltyReward",
    "TraderTypeSpecificReward",
    # 注册表和工厂
    "RewardFunctionRegistry",
    "RewardFunctionFactory",
    # 增强版奖励机制
    "EnhancedRewardMechanism",
    # 契约接口
    "IRewardFunction",
    "IRewardFunctionRegistry",
    "RewardFunctionConfig",
    "RewardCalculationContext",
    "RewardResult",
    "RewardFunctionType",
]

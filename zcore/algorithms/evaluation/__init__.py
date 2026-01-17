"""Compatibility shims for legacy import surfaces.

Canonical evaluation stack lives under `zcore.evaluation`.
Modules under `zcore.algorithms.evaluation` are being deprecated and will be
removed once all call sites have migrated.
"""

from zcore.evaluation import (
    EnhancedRewardMechanism,
    IRewardFunction,
    IRewardFunctionRegistry,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionFactory,
    RewardFunctionRegistry,
    RewardFunctionType,
    RewardResult,
    SSOTEvaluator,
)

__all__ = [
    "SSOTEvaluator",
    "RewardFunctionRegistry",
    "RewardFunctionFactory",
    "EnhancedRewardMechanism",
    "IRewardFunction",
    "IRewardFunctionRegistry",
    "RewardFunctionConfig",
    "RewardCalculationContext",
    "RewardResult",
    "RewardFunctionType",
]

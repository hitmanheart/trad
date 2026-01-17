"""Compatibility shim: keep legacy module path stable.

Canonical implementation lives in: zcore.evaluation.reward_registry
"""

from zcore.evaluation.reward_registry import RewardFunctionRegistry

__all__ = ["RewardFunctionRegistry"]

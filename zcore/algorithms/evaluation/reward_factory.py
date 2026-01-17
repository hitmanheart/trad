"""Compatibility shim: keep legacy module path stable.

Canonical implementation lives in: zcore.evaluation.reward_factory
"""

from zcore.evaluation.reward_factory import RewardFunctionFactory

__all__ = ["RewardFunctionFactory"]

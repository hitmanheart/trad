"""Compatibility shim: keep legacy module path stable.

Canonical implementation lives in: zcore.evaluation.enhanced_reward_mechanism
"""

from zcore.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism

__all__ = ["EnhancedRewardMechanism"]

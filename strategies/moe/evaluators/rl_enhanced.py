"""Legacy path shim for RL enhanced evaluator.

Re-export the training-domain implementation so patch paths remain stable.
"""

from strategies.ai_traders.evaluators.rl_enhanced import (  # noqa: F401
    GYM_AVAILABLE,
    _collect_episode_data_enhanced,
    _evaluate_policy_safe,
    evaluate_rl_enhanced,
)

__all__ = [
    "GYM_AVAILABLE",
    "_collect_episode_data_enhanced",
    "_evaluate_policy_safe",
    "evaluate_rl_enhanced",
]

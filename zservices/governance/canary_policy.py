"""canary_policy (shim)

Keep a single SSOT for canary policy implementations by re-exporting the zcore
module. This avoids contract drift between zservices and zcore.

NOTE: This is an intentional migration shim (thin re-export only).
"""

from zcore.rules.governance.canary_policy import (
    BaseCanaryPolicy,
    BayesianABPolicy,
    ContextualCanaryPolicy,
    MultiCriteriaPolicy,
    SharpeRatioPolicy,
)

__all__ = [
    "BaseCanaryPolicy",
    "SharpeRatioPolicy",
    "MultiCriteriaPolicy",
    "ContextualCanaryPolicy",
    "BayesianABPolicy",
]

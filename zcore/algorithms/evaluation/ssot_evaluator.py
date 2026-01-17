"""Compatibility shim: keep legacy import path stable.

Canonical implementation lives in: zcore.evaluation.ssot_evaluator.SSOTEvaluator

This module will be removed once all call sites have migrated.
"""

from zcore.evaluation.ssot_evaluator import SSOTEvaluator

__all__ = ["SSOTEvaluator"]

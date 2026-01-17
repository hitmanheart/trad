"""Compatibility shim: keep legacy import path stable.

Canonical implementation lives in:
  zcore.evaluation.dynamic_parameter_adjuster.DynamicParameterAdjuster

This module will be removed once all call sites have migrated.
"""

from zcore.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster

__all__ = ["DynamicParameterAdjuster"]

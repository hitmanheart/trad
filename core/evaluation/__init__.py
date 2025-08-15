"""
SSOT-Evaluation 统一评估库

该包提供了统一的评估接口，用于评估策略、模型和交易员的性能。
实现了SSOT (Single Source of Truth) 规范，确保评估结果的一致性和可比性。
"""

from .ssot_evaluator import RewardMechanism, SSOTEvaluator

__all__ = ["RewardMechanism", "SSOTEvaluator"]
__version__ = "0.1.0"

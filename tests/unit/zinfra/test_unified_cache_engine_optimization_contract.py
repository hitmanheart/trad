"""
文件路径：tests/unit/zinfra/test_unified_cache_engine_optimization_contract.py
文件名：test_unified_cache_engine_optimization_contract.py
文件职责：验证统一缓存引擎应用优化结果时使用 OptimizationResult 契约。
"""

from __future__ import annotations

import inspect

from zinfra.web_performance.unified_cache_engine.cache_optimizer import (
    OptimizationResult,
    OptimizationType,
)
from zinfra.web_performance.unified_cache_engine.unified_cache_engine import UnifiedCacheEngine


def test_unified_cache_engine_apply_optimization_uses_result_contract() -> None:
    signature = inspect.signature(UnifiedCacheEngine._apply_optimization)

    assert signature.parameters["optimization"].annotation is OptimizationResult


def test_unified_cache_engine_apply_optimization_keeps_success_path() -> None:
    engine = UnifiedCacheEngine()
    optimization = OptimizationResult(
        cache_name="demo",
        optimization_type=OptimizationType.TTL_OPTIMIZATION,
        old_config={"ttl": 60},
        new_config={"ttl": 120},
        expected_improvement=0.1,
        confidence=0.9,
        reason="raise ttl",
    )

    assert engine._apply_optimization("demo", optimization) is True

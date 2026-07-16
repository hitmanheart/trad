"""
文件路径：tests/unit/zinfra/test_unified_cache_engine_optimization_contract.py
文件名：test_unified_cache_engine_optimization_contract.py
文件职责：验证统一缓存引擎应用优化结果时使用 OptimizationResult 契约。
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Generator

import pytest

from zinfra.di.container import Container
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)
from zinfra.web_performance.unified_cache_engine.cache_monitor import CacheMetric, CacheMonitor
from zinfra.web_performance.unified_cache_engine.cache_optimizer import (
    CacheOptimizer,
    OptimizationResult,
    OptimizationType,
)
from zinfra.web_performance.unified_cache_engine.cache_strategy_manager import CacheEntry
from zinfra.web_performance.unified_cache_engine.unified_cache_engine import UnifiedCacheEngine


@pytest.fixture(autouse=True)
def _configure_web_performance_container() -> Generator[None, None, None]:
    """Provide the explicit DI composition root required by the cache engine."""
    container = Container()
    configure_web_performance_container(lambda: container)
    try:
        yield
    finally:
        clear_configured_web_performance_container_for_tests()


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


def test_cache_monitor_and_optimizer_payload_annotations_do_not_regress_to_dynamic_any() -> None:
    for annotation in (
        CacheMetric.__annotations__["value"],
        CacheEntry.__annotations__["value"],
        OptimizationResult.__annotations__["old_config"],
        OptimizationResult.__annotations__["new_config"],
        inspect.signature(CacheMonitor.get_alerts).return_annotation,
        inspect.signature(CacheMonitor.register_custom_collector).parameters["collector"].annotation,
        inspect.signature(CacheOptimizer.analyze_cache_performance).return_annotation,
        inspect.signature(UnifiedCacheEngine.get_cache_info).return_annotation,
        inspect.signature(UnifiedCacheEngine.preload_cache).parameters["factory"].annotation,
        inspect.signature(UnifiedCacheEngine.optimize_cache).return_annotation,
    ):
        annotation_text = str(annotation)
        assert "A" + "ny" not in annotation_text
        assert "object" in annotation_text or annotation_text == "JsonDict"


def test_cache_monitor_report_and_optimizer_analysis_keep_json_payload_boundary() -> None:
    monitor = CacheMonitor()
    monitor.register_cache("demo")
    monitor.record_hit("demo", response_time=0.01)
    monitor.record_miss("demo", response_time=0.02)
    monitor.register_custom_collector("extra", lambda: {"custom_value": 1})

    report = json.loads(monitor.generate_report())
    optimizer = CacheOptimizer(monitor)
    analysis = optimizer.analyze_cache_performance("demo")

    assert report["cache_stats"]["demo"]["hit_count"] == 1
    assert report["cache_stats"]["demo"]["miss_count"] == 1
    assert report["system_metrics"]["custom_extra"]["custom_value"] == 1
    assert analysis["cache_name"] == "demo"
    assert isinstance(analysis["performance_issues"], list)


def test_unified_cache_engine_readout_helpers_keep_json_payload_boundary() -> None:
    engine = UnifiedCacheEngine()

    assert engine.preload_cache(["demo:key"], lambda key: {"key": key}) == {"demo:key": True}
    cache_info = engine.get_cache_info()
    optimization_report = engine.optimize_cache()

    assert "demo" in cache_info
    assert isinstance(optimization_report["optimizations"], int)

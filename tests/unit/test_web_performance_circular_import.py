# 路径：tests/unit/test_web_performance_circular_import.py
# 文件：test_web_performance_circular_import.py
# 职责：回归测试：确保 web_performance 合同层与实现层导入不会触发循环导入。

from __future__ import annotations

import importlib
from collections.abc import Callable
from inspect import Parameter, signature
from typing import get_args, get_origin

import pytest

from zinfra.di.container import Container
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)


def _assert_object_payload_annotation(annotation: object) -> None:
    annotation_text = str(annotation)
    assert "A" + "ny" not in annotation_text
    assert "object" in annotation_text or annotation_text == "JsonDict"


def test_import_i_optimizer_does_not_trigger_circular_import() -> None:
    optimizer_module = importlib.import_module("zinfra.web_performance.contracts.i_optimizer")
    assert optimizer_module.IOptimizer.__name__ == "IOptimizer"


def test_import_optimization_engine_does_not_trigger_circular_import() -> None:
    engine_module = importlib.import_module("zinfra.web_performance.optimization_engine")
    assert engine_module.__name__ == "zinfra.web_performance.optimization_engine"


def test_contracts_lazy_getattr_resolves_known_interface() -> None:
    contracts = importlib.import_module("zinfra.web_performance.contracts")

    assert contracts.__getattr__("IOptimizer").__name__ == "IOptimizer"
    with pytest.raises(AttributeError):
        contracts.__getattr__("MissingContract")


def test_optimizer_measure_performance_keeps_variadic_object_contract() -> None:
    optimizer_module = importlib.import_module("zinfra.web_performance.contracts.i_optimizer")
    sig = signature(optimizer_module.IOptimizer.measure_performance)

    args_param = sig.parameters["args"]
    kwargs_param = sig.parameters["kwargs"]
    assert args_param.kind == Parameter.VAR_POSITIONAL
    assert kwargs_param.kind == Parameter.VAR_KEYWORD
    assert args_param.annotation is object
    assert kwargs_param.annotation is object


def test_unified_optimization_engine_public_helpers_keep_object_contract() -> None:
    engine_module = importlib.import_module(
        "zinfra.web_performance.optimization_engine.unified_optimization_engine"
    )
    engine_cls = engine_module.UnifiedOptimizationEngine

    cached_loader_sig = signature(engine_cls.cached_data_loader)
    dataframe_sig = signature(engine_cls.optimize_dataframe_display)

    assert cached_loader_sig.parameters["kwargs"].kind == Parameter.VAR_KEYWORD
    assert cached_loader_sig.parameters["kwargs"].annotation is object
    assert cached_loader_sig.return_annotation is object
    assert dataframe_sig.parameters["df"].annotation is object
    assert dataframe_sig.return_annotation is object


def test_unified_optimization_engine_readout_helpers_keep_object_payload_contract() -> None:
    engine_module = importlib.import_module(
        "zinfra.web_performance.optimization_engine.unified_optimization_engine"
    )
    engine_cls = engine_module.UnifiedOptimizationEngine

    for method_name in (
        "get_session_status",
        "analyze_performance",
        "get_engine_stats",
        "get_optimization_suggestions",
        "measure_performance",
    ):
        return_annotation = signature(getattr(engine_cls, method_name)).return_annotation
        assert "A" + "ny" not in str(return_annotation)

    suggestions_annotation = signature(engine_cls.get_optimization_suggestions).return_annotation
    suggestions_args = get_args(suggestions_annotation)
    assert get_origin(suggestions_annotation) is list
    assert suggestions_args == (dict[str, object],)


def test_optimization_strategy_payload_contracts_do_not_regress_to_dynamic_any() -> None:
    types_module = importlib.import_module("zinfra.web_performance.contracts.optimization_types")
    strategy_module = importlib.import_module(
        "zinfra.web_performance.optimization_engine.optimization_strategy_manager"
    )
    scheduler_module = importlib.import_module(
        "zinfra.web_performance.optimization_engine.optimization_scheduler"
    )

    result_annotations = types_module.OptimizationResult.__annotations__
    config_annotations = strategy_module.OptimizationConfig.__annotations__
    task_annotations = scheduler_module.OptimizationTask.__annotations__

    for annotation in (
        result_annotations["old_config"],
        result_annotations["new_config"],
        result_annotations["metrics"],
        config_annotations["parameters"],
        task_annotations["target_config"],
        task_annotations["metadata"],
    ):
        _assert_object_payload_annotation(annotation)


def test_performance_analyzer_payload_contracts_do_not_regress_to_dynamic_any() -> None:
    analyzer_module = importlib.import_module(
        "zinfra.web_performance.optimization_engine.performance_analyzer"
    )

    issue_annotations = analyzer_module.PerformanceIssue.__annotations__
    result_annotations = analyzer_module.AnalysisResult.__annotations__
    summary_return = signature(analyzer_module.PerformanceAnalyzer.get_analysis_summary).return_annotation

    for annotation in (
        issue_annotations["metadata"],
        result_annotations["metadata"],
        summary_return,
    ):
        _assert_object_payload_annotation(annotation)


def test_performance_monitor_payload_contracts_do_not_regress_to_dynamic_any() -> None:
    monitor_contract_module = importlib.import_module(
        "zinfra.web_performance.contracts.i_performance_monitor"
    )
    monitor_impl_module = importlib.import_module(
        "zinfra.web_performance.core_engine.web_performance_monitor"
    )

    contract_cls = monitor_contract_module.IPerformanceMonitor
    impl_cls = monitor_impl_module.WebPerformanceMonitor

    for annotation in (
        signature(contract_cls.get_metric_summary).return_annotation,
        signature(contract_cls.generate_report).return_annotation,
        signature(contract_cls.register_custom_collector).parameters["collector"].annotation,
        signature(impl_cls.__init__).parameters["config"].annotation,
        signature(impl_cls.get_performance_report).return_annotation,
        signature(impl_cls.register_custom_collector).parameters["collect_func"].annotation,
        monitor_impl_module.MetricCollector.__annotations__["collect_func"],
    ):
        _assert_object_payload_annotation(annotation)

    record_gauge_tags = signature(impl_cls.record_gauge).parameters["tags"].annotation
    assert "A" + "ny" not in str(record_gauge_tags)
    assert "str" in str(record_gauge_tags)


def test_unified_refresh_manager_register_component_keeps_object_callback_contract() -> None:
    refresh_module = importlib.import_module(
        "zinfra.web_performance.smart_refresh_engine.unified_refresh_manager"
    )
    refresh_contract_module = importlib.import_module(
        "zinfra.web_performance.contracts.i_refresh_manager"
    )

    sig = signature(refresh_module.UnifiedRefreshManager.register_component)
    status_sig = signature(refresh_module.UnifiedRefreshManager.get_refresh_status)
    contract_register_sig = signature(refresh_contract_module.IRefreshManager.register_component)
    contract_status_sig = signature(refresh_contract_module.IRefreshManager.get_refresh_status)

    _assert_object_payload_annotation(contract_register_sig.parameters["refresh_func"].annotation)
    _assert_object_payload_annotation(contract_status_sig.return_annotation)
    assert sig.parameters["refresh_func"].annotation == "Callable[..., object]"
    _assert_object_payload_annotation(status_sig.return_annotation)
    assert refresh_module.ComponentInfo.__annotations__["refresh_callback"] == "Callable[[], object]"


def test_refresh_strategy_scheduler_payload_contracts_do_not_regress_to_dynamic_any() -> None:
    refresh_package = importlib.import_module("zinfra.web_performance.smart_refresh_engine")
    strategy_module = importlib.import_module(
        "zinfra.web_performance.smart_refresh_engine.refresh_strategy"
    )
    scheduler_module = importlib.import_module(
        "zinfra.web_performance.smart_refresh_engine.refresh_scheduler"
    )

    for annotation in (
        signature(refresh_package.get_unified_refresh_manager).parameters["config"].annotation,
        strategy_module.RefreshDecision.__annotations__["metadata"],
        strategy_module.RefreshContext.__annotations__["current_state"],
        strategy_module.RefreshContext.__annotations__["metadata"],
        signature(strategy_module.RefreshStrategy.__init__).parameters["config"].annotation,
        signature(strategy_module.RefreshStrategy.get_strategy_stats).return_annotation,
        scheduler_module.RefreshTask.__annotations__["callback"],
        scheduler_module.RefreshTask.__annotations__["result"],
        scheduler_module.RefreshTask.__annotations__["metadata"],
        signature(scheduler_module.RefreshScheduler.__init__).parameters["config"].annotation,
        signature(scheduler_module.RefreshScheduler.schedule_task).parameters["callback"].annotation,
        signature(scheduler_module.RefreshScheduler.schedule_task).parameters["metadata"].annotation,
    ):
        _assert_object_payload_annotation(annotation)


def test_unified_cache_engine_keeps_object_value_contract() -> None:
    cache_module = importlib.import_module(
        "zinfra.web_performance.unified_cache_engine.unified_cache_engine"
    )

    backend_get_sig = signature(cache_module.CacheBackend.get)
    backend_set_sig = signature(cache_module.CacheBackend.set)
    engine_get_sig = signature(cache_module.UnifiedCacheEngine.get)
    engine_set_sig = signature(cache_module.UnifiedCacheEngine.set)
    get_or_set_sig = signature(cache_module.UnifiedCacheEngine.get_or_set)

    assert backend_get_sig.return_annotation is object
    assert backend_set_sig.parameters["value"].annotation is object
    assert engine_get_sig.parameters["default"].annotation is object
    assert engine_get_sig.return_annotation is object
    assert engine_set_sig.parameters["value"].annotation is object
    assert get_or_set_sig.parameters["factory"].annotation == Callable[[], object]
    assert get_or_set_sig.return_annotation is object

    backend = cache_module.MemoryCacheBackend("unit_contract")
    payload = {"rows": [1, 2, 3], "status": "ok"}
    assert backend.set("payload", payload) is True
    assert backend.get("payload") == payload
    assert backend.get("missing") is None


def test_web_performance_package_getters_share_module_singletons() -> None:
    container = Container()
    configure_web_performance_container(lambda: container)
    package = importlib.import_module("zinfra.web_performance")
    manager_module = importlib.import_module(
        "zinfra.web_performance.core_engine.web_performance_manager"
    )
    cache_module = importlib.import_module(
        "zinfra.web_performance.unified_cache_engine.unified_cache_engine"
    )
    cache_package = importlib.import_module("zinfra.web_performance.unified_cache_engine")

    manager_module.reset_web_performance_manager()
    cache_module.reset_unified_cache_engine()
    try:
        assert package.get_web_performance_manager() is manager_module.get_web_performance_manager()
        assert cache_package.get_unified_cache_engine() is cache_module.get_unified_cache_engine()
    finally:
        manager_module.reset_web_performance_manager()
        cache_module.reset_unified_cache_engine()
        clear_configured_web_performance_container_for_tests()

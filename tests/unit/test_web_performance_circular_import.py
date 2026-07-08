# 路径：tests/unit/test_web_performance_circular_import.py
# 文件：test_web_performance_circular_import.py
# 职责：回归测试：确保 web_performance 合同层与实现层导入不会触发循环导入。

from __future__ import annotations

import importlib
from collections.abc import Callable
from inspect import Parameter, signature

import pytest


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


def test_unified_refresh_manager_register_component_keeps_object_callback_contract() -> None:
    refresh_module = importlib.import_module(
        "zinfra.web_performance.smart_refresh_engine.unified_refresh_manager"
    )

    sig = signature(refresh_module.UnifiedRefreshManager.register_component)
    assert sig.parameters["refresh_func"].annotation == "Callable[..., object]"
    assert refresh_module.ComponentInfo.__annotations__["refresh_callback"] == "Callable[[], object]"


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

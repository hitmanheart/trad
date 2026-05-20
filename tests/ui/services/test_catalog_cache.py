#!/usr/bin/env python3
# mypy: ignore-errors
"""Tests for ui.services.catalog_cache module."""

import importlib
import sys
import types
from unittest.mock import MagicMock

import pytest


class _CacheDecorator:
    """Minimal replacement for streamlit.cache_data."""

    def __call__(self, *decorator_args, **decorator_kwargs):
        def decorator(func):
            cache: dict[tuple, object] = {}

            def wrapper(*args, **kwargs):
                key = (args, tuple(sorted(kwargs.items())))
                if key not in cache:
                    cache[key] = func(*args, **kwargs)
                return cache[key]

            def clear():
                cache.clear()

            wrapper.clear = clear  # mimic Streamlit cache API
            return wrapper

        return decorator


@pytest.fixture
def catalog_cache_module(monkeypatch):
    cache_decorator = _CacheDecorator()
    stub_streamlit = types.SimpleNamespace(cache_data=cache_decorator)
    monkeypatch.setitem(sys.modules, "streamlit", stub_streamlit)

    sys.modules.pop("zui.services.catalog_cache", None)
    module = importlib.import_module("zui.services.catalog_cache")

    stub_service = MagicMock()
    stub_service.get_ui_data_model = MagicMock(return_value={"payload": object()})
    monkeypatch.setattr(module, "get_catalog_ui_service", lambda: stub_service)

    return module, stub_service


def test_get_catalog_ui_model_caches_calls(catalog_cache_module):
    module, stub_service = catalog_cache_module

    first = module.get_catalog_ui_model(include_detailed=False)
    second = module.get_catalog_ui_model(include_detailed=False)

    assert first is second
    stub_service.get_ui_data_model.assert_called_once()


def test_get_catalog_ui_model_uses_redis_before_service(catalog_cache_module, monkeypatch):
    module, stub_service = catalog_cache_module
    monkeypatch.setattr(module, "readout_cache_get_json", lambda _key: {"catalog": {"status": "active"}})

    out = module.get_catalog_ui_model(include_detailed=False)

    assert out == {"catalog": {"status": "active"}}
    stub_service.get_ui_data_model.assert_not_called()


def test_get_catalog_ui_model_sets_redis_after_service(catalog_cache_module, monkeypatch):
    module, stub_service = catalog_cache_module
    writes = []
    stub_service.get_ui_data_model.return_value = {"catalog": {"status": "active"}}
    monkeypatch.setattr(module, "readout_cache_get_json", lambda _key: None)
    monkeypatch.setattr(
        module,
        "readout_cache_set_json",
        lambda key, payload, ttl_seconds: writes.append((key, payload, ttl_seconds)) or True,
    )

    out = module.get_catalog_ui_model(include_detailed=True)

    assert out == {"catalog": {"status": "active"}}
    assert writes[0][1] == {"catalog": {"status": "active"}}
    assert writes[0][2] == 120


def test_force_refresh_triggers_reload(catalog_cache_module):
    module, stub_service = catalog_cache_module

    module.get_catalog_ui_model(include_detailed=True)
    stub_service.get_ui_data_model.reset_mock()

    module.get_catalog_ui_model(include_detailed=True, force_refresh=True)

    stub_service.get_ui_data_model.assert_called_once()


def test_clear_catalog_ui_model_cache_resets_store(catalog_cache_module):
    module, stub_service = catalog_cache_module

    module.get_catalog_ui_model(cache_key_suffix="demo")
    module.clear_catalog_ui_model_cache()

    stub_service.get_ui_data_model.reset_mock()
    module.get_catalog_ui_model(cache_key_suffix="demo")

    stub_service.get_ui_data_model.assert_called_once()


def test_clear_catalog_ui_model_cache_deletes_default_redis_keys(catalog_cache_module, monkeypatch):
    module, _stub_service = catalog_cache_module
    deleted = []
    monkeypatch.setattr(module, "readout_cache_delete", lambda key: deleted.append(key) or True)

    module.clear_catalog_ui_model_cache()

    assert len(deleted) == 2
    assert all("catalog_ui_model" in key for key in deleted)

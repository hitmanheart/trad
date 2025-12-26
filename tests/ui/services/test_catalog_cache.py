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

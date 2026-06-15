"""Caching helpers for catalog UI data models."""

from __future__ import annotations

import hashlib
from typing import Protocol, cast

import streamlit as st

from zservices.preflight.redis_readout_cache_service import (
    CATALOG_UI_MODEL_KEY_PREFIX,
    readout_cache_delete,
    readout_cache_get_json,
    readout_cache_set_json,
)
from zui.services.shared_resources import get_catalog_ui_service

CatalogUIModel = dict[str, object]


class _CatalogUIDataProvider(Protocol):
    def get_ui_data_model(
        self,
        *,
        include_detailed_coverage: bool,
        force_refresh: bool,
        cache_key_suffix: str | None,
    ) -> CatalogUIModel:
        """Return the catalog UI model consumed by data-management views."""


def _catalog_ui_redis_key(include_detailed: bool, cache_key_suffix: str | None) -> str:
    suffix = str(cache_key_suffix or "default")
    digest = hashlib.sha1(suffix.encode("utf-8")).hexdigest()[:12]
    detail_flag = "detailed" if include_detailed else "summary"
    return f"{CATALOG_UI_MODEL_KEY_PREFIX}:{detail_flag}:{digest}"


@st.cache_data(ttl=120, show_spinner=False)
def _load_catalog_ui_model(
    include_detailed: bool, cache_key_suffix: str | None
) -> CatalogUIModel:
    """Load catalog UI model with shared service and cache the result."""
    redis_key = _catalog_ui_redis_key(include_detailed, cache_key_suffix)
    cached = readout_cache_get_json(redis_key)
    if cached is not None:
        return cached

    service = cast(_CatalogUIDataProvider, get_catalog_ui_service())
    model = service.get_ui_data_model(
        include_detailed_coverage=include_detailed,
        force_refresh=False,
        cache_key_suffix=cache_key_suffix,
    )
    if isinstance(model, dict):
        readout_cache_set_json(redis_key, model, ttl_seconds=120)
    return model


def get_catalog_ui_model(
    include_detailed: bool = False,
    *,
    force_refresh: bool = False,
    cache_key_suffix: str | None = None,
) -> CatalogUIModel:
    """Return catalog UI model leveraging shared cache."""
    redis_key = _catalog_ui_redis_key(include_detailed, cache_key_suffix)
    if force_refresh:
        _load_catalog_ui_model.clear()
        try:
            service = cast(_CatalogUIDataProvider, get_catalog_ui_service())
            model = service.get_ui_data_model(
                include_detailed_coverage=include_detailed,
                force_refresh=True,
                cache_key_suffix=cache_key_suffix,
            )
            if isinstance(model, dict):
                readout_cache_set_json(redis_key, model, ttl_seconds=120)
            return model
        except (RuntimeError, OSError, TypeError, ValueError):
            return {}

    try:
        return _load_catalog_ui_model(include_detailed, cache_key_suffix)
    except (RuntimeError, OSError, TypeError, ValueError):
        # 不做演示/模拟数据兜底：由页面层负责展示空态/错误提示
        return {}


def clear_catalog_ui_model_cache() -> None:
    """Clear cached catalog UI models."""
    _load_catalog_ui_model.clear()
    readout_cache_delete(_catalog_ui_redis_key(False, None))
    readout_cache_delete(_catalog_ui_redis_key(True, None))

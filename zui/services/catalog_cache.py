"""Caching helpers for catalog UI data models."""

from __future__ import annotations

from typing import Any

import streamlit as st

from zui.services.shared_resources import get_catalog_ui_service


@st.cache_data(ttl=120, show_spinner=False)
def _load_catalog_ui_model(include_detailed: bool, cache_key_suffix: str | None) -> Any:
    """Load catalog UI model with shared service and cache the result."""
    service = get_catalog_ui_service()
    return service.get_ui_data_model(
        include_detailed_coverage=include_detailed,
        force_refresh=False,
        cache_key_suffix=cache_key_suffix,
    )


def get_catalog_ui_model(
    include_detailed: bool = False,
    *,
    force_refresh: bool = False,
    cache_key_suffix: str | None = None,
) -> Any:
    """Return catalog UI model leveraging shared cache."""
    if force_refresh:
        _load_catalog_ui_model.clear()
        try:
            service = get_catalog_ui_service()
            return service.get_ui_data_model(
                include_detailed_coverage=include_detailed,
                force_refresh=True,
                cache_key_suffix=cache_key_suffix,
            )
        except Exception:
            return {}

    try:
        return _load_catalog_ui_model(include_detailed, cache_key_suffix)
    except Exception:
        # 不做演示/模拟数据兜底：由页面层负责展示空态/错误提示
        return {}


def clear_catalog_ui_model_cache() -> None:
    """Clear cached catalog UI models."""
    _load_catalog_ui_model.clear()

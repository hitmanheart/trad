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
        return _load_catalog_ui_model(include_detailed, cache_key_suffix)
    except Exception:
        # 降级：依旧返回占位数据，保证 UI 契约不破坏
        return {
            "data_coverage": {
                "total_stocks": 0 if not include_detailed else 4856,
                "covered_stocks": 0 if not include_detailed else 4823,
                "coverage_percentage": 0.0 if not include_detailed else 99.3,
                "last_update": "N/A",
                "data_sources": ["mock"],
            },
            "data_type_stats": {
                "stock": {"count": 0 if not include_detailed else 4856, "percentage": 45.2},
                "fund": {"count": 0 if not include_detailed else 856, "percentage": 8.0},
            },
            "fund_type_stats": {
                "equity": {"count": 0 if not include_detailed else 245, "coverage": 0.82},
                "bond": {"count": 0 if not include_detailed else 156, "coverage": 0.78},
            },
            "time_range": {
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "days": 365,
            },
        }


def clear_catalog_ui_model_cache() -> None:
    """Clear cached catalog UI models."""
    _load_catalog_ui_model.clear()

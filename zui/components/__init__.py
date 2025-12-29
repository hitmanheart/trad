#!/usr/bin/env python3
# mypy: ignore-errors
"""
ZUI Components Package

Reusable UI components for the ZUI framework.

Note:
- This package must not provide mock/demo data in production surfaces.
- If a component is missing, fail fast with an ImportError rather than silently
  degrading to mock mode.
"""

from __future__ import annotations

from .metrics_grid import MetricsGrid, render_metrics_grid

try:
    from .data_management.data_operations import DataOperationsComponent
except ImportError as e:  # noqa: BLE001
    raise ImportError("DataOperationsComponent is unavailable; check zui/components/data_management") from e

try:
    from .data_management.data_overview import DataOverviewComponent
except ImportError as e:  # noqa: BLE001
    raise ImportError("DataOverviewComponent is unavailable; check zui/components/data_management") from e

try:
    from .data_management.data_statistics import DataStatisticsComponent
except ImportError as e:  # noqa: BLE001
    raise ImportError("DataStatisticsComponent is unavailable; check zui/components/data_management") from e

__all__ = [
    "MetricsGrid",
    "render_metrics_grid",
    "DataOperationsComponent",
    "DataOverviewComponent",
    "DataStatisticsComponent",
]

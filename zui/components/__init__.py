#!/usr/bin/env python3
# mypy: ignore-errors
"""
ZUI Components Package

Reusable UI components for the ZUI framework
"""

from .metrics_grid import MetricsGrid, render_metrics_grid

# 条件导入DataOperationsComponent，避免导入错误
try:
    from .data_management.data_operations import DataOperationsComponent

    _data_operations_available = True
except ImportError:
    # 提供Mock实现
    class DataOperationsComponent:
        """Mock数据操作组件"""

        def __init__(self, *args, **kwargs):
            self.status = "mock_active"

        def render(self):
            """渲染Mock组件"""
            import streamlit as st

            st.info("DataOperationsComponent (Mock Mode)")
            return {"status": "rendered", "mode": "mock"}

        def get_status(self):
            """获取状态"""
            return self.status

    _data_operations_available = False

# 条件导入DataOverviewComponent，避免导入错误
try:
    from .data_management.data_overview import DataOverviewComponent

    _data_overview_available = True
except ImportError:
    # 提供Mock实现
    class DataOverviewComponent:
        """Mock数据概览组件"""

        def __init__(self, *args, **kwargs):
            self.status = "mock_active"

        def render(self):
            """渲染Mock组件"""
            import streamlit as st

            st.info("DataOverviewComponent (Mock Mode)")
            return {"status": "rendered", "mode": "mock"}

        def get_status(self):
            """获取状态"""
            return self.status

    _data_overview_available = False

# 条件导入DataStatisticsComponent，避免导入错误
try:
    from .data_management.data_statistics import DataStatisticsComponent

    _data_statistics_available = True
except ImportError:
    # 提供Mock实现
    class DataStatisticsComponent:
        """Mock数据统计组件"""

        def __init__(self, *args, **kwargs):
            self.status = "mock_active"

        def render(self):
            """渲染Mock组件"""
            import streamlit as st

            st.info("DataStatisticsComponent (Mock Mode)")
            return {"status": "rendered", "mode": "mock"}

        def get_status(self):
            """获取状态"""
            return self.status

    _data_statistics_available = False

__all__ = [
    "MetricsGrid",
    "render_metrics_grid",
    "DataOperationsComponent",
    "DataOverviewComponent",
    "DataStatisticsComponent",
]

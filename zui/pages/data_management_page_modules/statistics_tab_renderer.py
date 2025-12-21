"""文件路径: zui/pages/data_management_page_modules/statistics_tab_renderer.py
文件名: statistics_tab_renderer.py
主要功能/职责: 数据管理页的“统计分析”标签页渲染（最小实现，用于解除导入阻断并提供后续扩展入口）。
"""

from __future__ import annotations

from typing import Any

import streamlit as st


def render_statistics_tab(page: Any) -> None:
    """Render the statistics tab.

    Note: The page has been refactored to a modular architecture; this function is a
    minimal placeholder to keep import paths stable for legacy UI/tests.
    """

    st.subheader("统计分析")
    st.info("统计分析模块待完善：此处为迁移期占位入口（import/契约稳定）。")

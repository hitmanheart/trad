"""
文件路径：tests/unit/test_system_overview_render_switch.py
文件名：test_system_overview_render_switch.py
文件职责：验证系统概览页只渲染当前选中的分区，避免 tabs 口径导致所有重区块同时计算。
"""

from __future__ import annotations

from unittest.mock import patch

from zui.pages.system_overview_page import SystemOverviewPage


def test_system_overview_render_content_only_renders_selected_section() -> None:
    page = SystemOverviewPage()

    with (
        patch("zui.pages.system_overview_page.st.markdown"),
        patch("zui.pages.system_overview_page.st.info"),
        patch("zui.pages.system_overview_page.st.radio", return_value="periodic_workbench"),
        patch.object(page, "_render_system_status") as mock_status,
        patch.object(page, "_render_periodic_workbench") as mock_periodic,
        patch.object(page, "_render_scheduled_tasks") as mock_tasks,
        patch.object(page, "_render_service_management") as mock_service,
        patch.object(page, "_render_system_config") as mock_config,
    ):
        page.render_content()

    mock_periodic.assert_called_once()
    mock_status.assert_not_called()
    mock_tasks.assert_not_called()
    mock_service.assert_not_called()
    mock_config.assert_not_called()

from __future__ import annotations

from contextlib import nullcontext
from typing import Any, cast
from unittest.mock import patch

from zui.components.data_management.data_operations import DataOperationsComponent
from zui.components.data_management.data_overview import DataOverviewComponent


def test_data_operations_component_no_longer_renders_fake_action_tabs() -> None:
    component = DataOperationsComponent()

    with (
        patch("zui.components.data_management.data_operations.st.subheader"),
        patch("zui.components.data_management.data_operations.st.info"),
        patch("zui.components.data_management.data_operations.st.markdown"),
        patch("zui.components.data_management.data_operations.st.caption"),
        patch("zui.components.data_management.data_operations.st.tabs") as mock_tabs,
    ):
        cast(Any, component)._render_data_operations()

    mock_tabs.assert_not_called()


def test_data_overview_component_hides_unimplemented_refresh_buttons() -> None:
    component = DataOverviewComponent()

    button_labels: list[str] = []

    def _record_button(label: str, *args: Any, **kwargs: Any) -> bool:
        button_labels.append(label)
        return False

    with (
        patch(
            "zui.components.data_management.data_overview.st.columns",
            return_value=[nullcontext(), nullcontext(), nullcontext()],
        ),
        patch("zui.components.data_management.data_overview.st.subheader"),
        patch("zui.components.data_management.data_overview.st.button", side_effect=_record_button),
        patch("zui.components.data_management.data_overview.st.caption"),
        patch("zui.components.data_management.data_overview.get_catalog_ui_model"),
        patch.object(component, "get_service", return_value=None),
    ):
        cast(Any, component)._render_catalog_data_overview()

    assert "🔄 增量刷新（未接入）" not in button_labels
    assert "🔄 全量刷新（未接入）" not in button_labels

from __future__ import annotations

import ast
from contextlib import nullcontext
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from zinfra.di.container import Container
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)
from zui.components.data_management.data_operations import DataOperationsComponent
from zui.components.data_management.data_overview import DataOverviewComponent


def test_data_operations_component_no_longer_renders_fake_action_tabs() -> None:
    container = Container()
    configure_web_performance_container(lambda: container)
    try:
        component = DataOperationsComponent()
    finally:
        clear_configured_web_performance_container_for_tests()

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
    container = Container()
    configure_web_performance_container(lambda: container)
    try:
        component = DataOverviewComponent()
    finally:
        clear_configured_web_performance_container_for_tests()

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


def test_data_overview_readiness_gate_import_stays_top_level() -> None:
    path = Path("zui/components/data_management/data_overview.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    violations: list[int] = []
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zui.components.readiness_gate":
            continue
        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert violations == []


def test_data_management_component_contextlib_imports_stay_top_level() -> None:
    paths = [
        Path("zui/components/data_management/data_overview.py"),
        Path("zui/components/data_management/data_statistics.py"),
    ]

    violations: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node

        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module != "contextlib":
                continue
            parent = parents.get(node)
            while parent is not None:
                if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    violations.append(f"{path}:{node.lineno}")
                    break
                parent = parents.get(parent)

    assert violations == []

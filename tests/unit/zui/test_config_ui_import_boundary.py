"""
文件路径：tests/unit/zui/test_config_ui_import_boundary.py
文件名：test_config_ui_import_boundary.py
文件职责：保护配置展示 UI 的 local import 治理边界，避免只读配置依赖回流到函数内。
"""

from __future__ import annotations

import ast
from pathlib import Path


def _parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _inside_function(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    parent = parents.get(node)
    while parent is not None:
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return True
        parent = parents.get(parent)
    return False


def _local_import_violations(path: str, modules: set[str]) -> list[str]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=path)
    parents = _parent_map(tree)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in modules and _inside_function(node, parents):
            violations.append(f"{node.lineno}: from {node.module}")
        if isinstance(node, ast.Import):
            imported = {alias.name for alias in node.names}
            if imported.intersection(modules) and _inside_function(node, parents):
                violations.append(f"{node.lineno}: import {sorted(imported)}")
    return violations


def test_zinfra_config_imports_stay_top_level_in_readonly_config_ui() -> None:
    paths = [
        "zui/pages/data_management_page_modules/config_tab_renderer.py",
        "zui/pages/system_introspection_page.py",
        "zui/pages/system_overview_page.py",
    ]

    violations: list[str] = []
    for path in paths:
        violations.extend(f"{path}:{item}" for item in _local_import_violations(path, {"zinfra.config"}))

    assert violations == []


def test_trade_switches_unified_config_import_stays_top_level() -> None:
    violations = _local_import_violations(
        "zui/pages/trade_switches_page.py",
        {"config.unified_config_v2"},
    )

    assert violations == []


def test_stock_pool_stats_readonly_context_imports_stay_top_level() -> None:
    violations = _local_import_violations(
        "zui/pages/stock_pool_stats_page.py",
        {
            "config.unified_config_v2",
            "trad_data.stock_pool_factory",
        },
    )

    assert violations == []

"""
文件路径：tests/unit/zui/test_trading_plan_page_stdlib_import_boundary.py
文件名：test_trading_plan_page_stdlib_import_boundary.py
文件职责：保护交易计划 UI 页面的标准库 local import 治理边界。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_trading_plan_page_json_and_zoneinfo_imports_stay_top_level() -> None:
    path = Path("zui/pages/trading_plan_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parent_by_node: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_by_node[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        is_target = False
        if isinstance(node, ast.Import):
            is_target = "json" in {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            is_target = node.module == "zoneinfo" and "ZoneInfo" in {alias.name for alias in node.names}
        if not is_target:
            continue

        parent = parent_by_node.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(f"{parent.name}:{getattr(node, 'lineno', 0)}")
                break
            parent = parent_by_node.get(parent)

    assert violations == []

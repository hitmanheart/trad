"""
文件路径：tests/unit/zui/test_trading_plan_page_exporters_import_boundary.py
文件名：test_trading_plan_page_exporters_import_boundary.py
文件职责：保护交易计划页面导出 helper 的标准库 local import 治理边界。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_trading_plan_csv_exporter_io_import_stays_top_level() -> None:
    path = Path("zui/pages/trading_plan_page_modules/trading_plan_page_exporters.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parent_by_node: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_by_node[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "io" not in {alias.name for alias in node.names}:
            continue
        parent = parent_by_node.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(f"{parent.name}:{node.lineno}")
                break
            parent = parent_by_node.get(parent)

    assert violations == []

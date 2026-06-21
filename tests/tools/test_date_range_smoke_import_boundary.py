"""
文件路径：tests/tools/test_date_range_smoke_import_boundary.py
文件名：test_date_range_smoke_import_boundary.py
文件职责：保护 date_range_smoke 手工诊断脚本的轻量标准库导入边界，避免 traceback 回流到函数内。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_date_range_smoke_traceback_import_stays_top_level() -> None:
    path = Path("tools/diagnostics/date_range_smoke.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "traceback" not in {alias.name for alias in node.names}:
            continue
        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(str(node.lineno))
                break
            parent = parents.get(parent)

    assert violations == []

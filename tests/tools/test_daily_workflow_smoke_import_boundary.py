"""
文件路径：tests/tools/test_daily_workflow_smoke_import_boundary.py
文件名：test_daily_workflow_smoke_import_boundary.py
文件职责：保护每日工作流 diagnostics smoke 的 local import 治理边界，避免轻量任务类型导入回流到函数内。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_daily_workflow_smoke_task_type_import_stays_top_level() -> None:
    path = Path("tools/diagnostics/daily_workflow_smoke.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "share.types.business.data_types":
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert violations == []

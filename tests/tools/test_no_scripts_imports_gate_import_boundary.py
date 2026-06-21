"""
文件路径：tests/tools/test_no_scripts_imports_gate_import_boundary.py
文件名：test_no_scripts_imports_gate_import_boundary.py
文件职责：保护 no_scripts_imports_gate 的 local import 治理边界，避免 audit service 导入回流到函数内。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_no_scripts_imports_gate_audit_service_import_stays_top_level() -> None:
    path = Path("tools/checks/no_scripts_imports_gate.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zservices.preflight.import_surface_audit_service":
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert violations == []

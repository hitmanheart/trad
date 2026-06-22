"""
文件路径：tests/tools/test_no_scripts_imports_gate_import_boundary.py
文件名：test_no_scripts_imports_gate_import_boundary.py
文件职责：保护 no_scripts_imports_gate 的 import surface 治理边界，避免 audit service 导入回流到底层 service。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_no_scripts_imports_gate_uses_governance_inventory_canonical_entry() -> None:
    path = Path("tools/checks/no_scripts_imports_gate.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[int] = []
    canonical_import_lines: list[int] = []
    direct_service_import_lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module == "zservices.preflight.governance_inventory.index_service":
            canonical_import_lines.append(node.lineno)
        if node.module == "zservices.preflight.import_surface_audit_service":
            direct_service_import_lines.append(node.lineno)
            continue
        if node.module != "zservices.preflight.governance_inventory.index_service":
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert canonical_import_lines
    assert direct_service_import_lines == []
    assert violations == []

"""
文件路径：tests/tools/test_cache_performance_import_boundary.py
文件名：test_cache_performance_import_boundary.py
文件职责：保护 cache benchmark 工具的 local import 治理边界，避免 share interface 导入回流到函数内。
"""

from __future__ import annotations

import ast
from pathlib import Path


def _inside_function(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    parent = parents.get(node)
    while parent is not None:
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return True
        parent = parents.get(parent)
    return False


def test_cache_performance_imports_stay_top_level() -> None:
    path = Path("tools/benchmarks/cache_performance.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module not in {
            "share.interfaces.i_cache_manager",
            "zinfra.persistence.unified_data_manager",
        }:
            continue
        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []

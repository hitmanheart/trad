"""
文件路径：tests/unit/zui/test_status_service_import_boundaries.py
文件名：test_status_service_import_boundaries.py
文件职责：保护 zui status service 的轻量标准库导入边界，避免 hashlib/uuid 回流到函数内。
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


def test_enhanced_status_cache_hashlib_import_stays_top_level() -> None:
    path = Path("zui/services/enhanced_status_cache_manager.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "hashlib" in {alias.name for alias in node.names} and _inside_function(node, parents):
            violations.append(str(node.lineno))

    assert violations == []


def test_optimized_status_service_uuid_import_stays_top_level() -> None:
    path = Path("zui/services/optimized_status_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "uuid" in {alias.name for alias in node.names} and _inside_function(node, parents):
            violations.append(str(node.lineno))

    assert violations == []

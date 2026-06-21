"""
文件路径：tests/tools/test_tool_stdlib_import_boundaries.py
文件名：test_tool_stdlib_import_boundaries.py
文件职责：保护低风险工具脚本的标准库 local import 治理边界，避免已顶层化的轻量依赖回流。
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


def test_optuna_research_runtime_datetime_import_stays_top_level() -> None:
    path = Path("tools/optuna_research_runtime_helpers.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module == "datetime" and _inside_function(node, parents):
            violations.append(str(node.lineno))

    assert violations == []


def test_batch_update_datatype_json_import_stays_top_level() -> None:
    path = Path("tools/pytest/testing/batch_update_datatype_imports.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "json" in {alias.name for alias in node.names} and _inside_function(node, parents):
            violations.append(str(node.lineno))

    assert violations == []


def test_batch_update_datatype_sys_import_stays_top_level() -> None:
    path = Path("tools/pytest/testing/batch_update_datatype_imports.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "sys" in {alias.name for alias in node.names} and _inside_function(node, parents):
            violations.append(str(node.lineno))

    assert violations == []


def test_unified_metadata_recent_consistency_random_import_stays_top_level() -> None:
    path = Path("tools/diagnostics/unified_metadata_recent_consistency_check.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "random" in {alias.name for alias in node.names} and _inside_function(node, parents):
            violations.append(str(node.lineno))

    assert violations == []

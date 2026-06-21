"""
文件路径：tests/tools/test_stock_selection_cli_import_boundaries.py
文件名：test_stock_selection_cli_import_boundaries.py
文件职责：保护 stock-selection 只读/手工 CLI 的轻量依赖导入边界，避免 path_manager 回流到 main 内。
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


def test_stock_selection_cli_path_manager_imports_stay_top_level() -> None:
    paths = [
        "tools/build_sector_moneyflow_feature_research.py",
        "tools/build_stock_selection_factor_governance.py",
        "tools/build_stock_selection_quality_regime_slice.py",
        "tools/build_stock_selection_quality_snapshot.py",
        "tools/build_stock_selection_quality_weekly_rollup.py",
    ]

    violations: list[str] = []
    for path in paths:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=path)
        parents = _parent_map(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "config.path_manager":
                if _inside_function(node, parents):
                    violations.append(f"{path}:{node.lineno}: from {node.module}")
            if isinstance(node, ast.Import):
                imported = {alias.name for alias in node.names}
                if "config.path_manager" in imported and _inside_function(node, parents):
                    violations.append(f"{path}:{node.lineno}: import config.path_manager")

    assert violations == []


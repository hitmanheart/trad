"""
文件路径：tests/tools/test_tmp_selector_probe_import_boundaries.py
文件名：test_tmp_selector_probe_import_boundaries.py
文件职责：保护 research-only selector tmp probe 的轻量 helper 导入边界，避免已治理导入回流到函数内。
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


def test_stable_selector_boundary_probe_helper_imports_stay_top_level() -> None:
    path = "tools/tmp_stable_selector_boundary_feature_probe_20260520.py"
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=path)
    parents = _parent_map(tree)

    guarded_modules = {
        "share.utils.fina_indicator_pit",
        "trad_data.sources.local.local_loader",
    }
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module in guarded_modules and _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []


def test_trend_selector_propagation_probe_snapshot_day_import_stays_top_level() -> None:
    path = "tools/tmp_trend_selector_propagation_probe_20260520.py"
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=path)
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "tools.tmp_trend_candidate_generation_challenger_18d_probe_20260520":
            continue
        imported = {alias.name for alias in node.names}
        if "_load_snapshot_day" in imported and _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []

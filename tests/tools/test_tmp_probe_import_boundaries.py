"""
文件路径：tests/tools/test_tmp_probe_import_boundaries.py
文件名：test_tmp_probe_import_boundaries.py
文件职责：保护 research-only tmp probe 的轻量 sidecar loader 导入边界，避免 share 工具导入回流到函数内。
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


def test_tmp_probe_tradability_snapshot_loader_imports_stay_top_level() -> None:
    paths = [
        "tools/tmp_explorer_baseline_history_topk_replay_20260519.py",
        "tools/tmp_explorer_current_topk_formal_probe_20260519.py",
        "tools/tmp_explorer_topk_19d_value_probe_20260519.py",
        "tools/tmp_stable_candidate_generation_lite_18d_probe_20260520.py",
        "tools/tmp_trend_candidate_generation_challenger_18d_probe_20260520.py",
    ]

    violations: list[str] = []
    for path in paths:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=path)
        parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module != "share.utils.tradability_snapshot_loaders":
                continue
            if _inside_function(node, parents):
                violations.append(f"{path}:{node.lineno}")

    assert violations == []

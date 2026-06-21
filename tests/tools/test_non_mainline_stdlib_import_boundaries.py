"""
文件路径：tests/tools/test_non_mainline_stdlib_import_boundaries.py
文件名：test_non_mainline_stdlib_import_boundaries.py
文件职责：保护非主链工具/share helper 的标准库 local import 治理边界，避免已顶层化依赖回流。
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


def _assert_import_not_inside_function(path: str, *, import_name: str, import_from: bool = False) -> None:
    source_path = Path(path)
    tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if import_from:
            if isinstance(node, ast.ImportFrom) and node.module == import_name and _inside_function(node, parents):
                violations.append(str(node.lineno))
            continue
        if isinstance(node, ast.Import):
            imported = {alias.name for alias in node.names}
            if import_name in imported and _inside_function(node, parents):
                violations.append(str(node.lineno))

    assert violations == []


def test_stock_selection_feature_builders_json_imports_stay_top_level() -> None:
    _assert_import_not_inside_function("share/utils/stock_selection_feature_builders.py", import_name="json")
    _assert_import_not_inside_function(
        "share/utils/stock_selection_feature_builders_archive.py",
        import_name="json",
    )


def test_architecture_validator_argparse_import_stays_top_level() -> None:
    _assert_import_not_inside_function("tools/architecture/architecture_validator.py", import_name="argparse")


def test_git_upload_validator_subprocess_import_stays_top_level() -> None:
    _assert_import_not_inside_function("tools/git/git_upload_validator.py", import_name="subprocess")

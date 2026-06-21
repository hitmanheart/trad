"""
文件路径：tests/unit/zui/test_catalog_ui_data_service_import_boundary.py
文件名：test_catalog_ui_data_service_import_boundary.py
文件职责：保护 Catalog UI 数据服务的 zinfra 配置导入边界。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_catalog_ui_data_service_path_settings_import_stays_top_level() -> None:
    path = Path("zui/services/catalog_ui_data_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parent_by_node: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_by_node[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zinfra.config.path_settings":
            continue
        parent = parent_by_node.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(f"{parent.name}:{node.lineno}")
                break
            parent = parent_by_node.get(parent)

    assert violations == []

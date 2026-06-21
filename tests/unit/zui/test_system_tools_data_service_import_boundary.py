"""
文件路径：tests/unit/zui/test_system_tools_data_service_import_boundary.py
文件名：test_system_tools_data_service_import_boundary.py
文件职责：保护系统工具只读数据服务的 local import 治理边界，避免 scheduler defaults 再回流到函数内导入。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_system_tools_data_service_does_not_locally_import_scheduler_defaults() -> None:
    path = Path("zui/services/system_tools_data_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parent_by_node: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_by_node[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zservices.jobs.data_update_scheduler.defaults":
            continue
        parent = parent_by_node.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(f"{parent.name}:{node.lineno}")
                break
            parent = parent_by_node.get(parent)

    assert violations == []


def test_system_tools_data_service_does_not_locally_import_psutil() -> None:
    path = Path("zui/services/system_tools_data_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parent_by_node: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_by_node[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "psutil" not in {alias.name for alias in node.names}:
            continue
        parent = parent_by_node.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(f"{parent.name}:{node.lineno}")
                break
            parent = parent_by_node.get(parent)

    assert violations == []


def test_system_tools_data_service_does_not_locally_import_background_service_manager() -> None:
    path = Path("zui/services/system_tools_data_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parent_by_node: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_by_node[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zservices.services.background_service_manager":
            continue
        parent = parent_by_node.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(f"{parent.name}:{node.lineno}")
                break
            parent = parent_by_node.get(parent)

    assert violations == []

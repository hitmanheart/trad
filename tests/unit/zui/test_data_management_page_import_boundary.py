"""
文件路径：tests/unit/zui/test_data_management_page_import_boundary.py
文件名：test_data_management_page_import_boundary.py
文件职责：保护数据管理页的 local import 治理边界，避免已顶层导入的轻量/既有依赖回流到函数内。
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


def test_data_management_page_streamlit_and_logging_imports_stay_top_level() -> None:
    path = Path("zui/pages/data_management_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        imported = {alias.name for alias in node.names}
        if not imported.intersection({"streamlit", "logging"}):
            continue

        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {sorted(imported)}")

    assert violations == []


def test_data_management_page_base_page_module_import_stays_top_level() -> None:
    path = Path("zui/pages/data_management_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        imported = {alias.name for alias in node.names}
        if "zui.base.base_page" not in imported:
            continue
        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {sorted(imported)}")

    assert violations == []


def test_data_management_page_legacy_adapter_imports_stay_top_level() -> None:
    path = Path("zui/pages/data_management_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zui.pages.data_management_page_modules.download_business_logic":
            continue
        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []


def test_statistics_tab_stdlib_scan_imports_stay_top_level() -> None:
    path = Path("zui/pages/data_management_page_modules/statistics_tab_renderer.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module not in {"datetime", "pathlib"}:
            continue
        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []


def test_simplified_download_readonly_status_imports_stay_top_level() -> None:
    path = Path("zui/pages/data_management_page_modules/simplified_download_tab.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported = {alias.name for alias in node.names}
            if "json" in imported and _inside_function(node, parents):
                violations.append(f"{node.lineno}: json")
        if isinstance(node, ast.ImportFrom):
            if node.module == "pathlib" and _inside_function(node, parents):
                violations.append(f"{node.lineno}: pathlib")

    assert violations == []


def test_simplified_download_data_type_config_import_stays_top_level() -> None:
    path = Path("zui/pages/data_management_page_modules/simplified_download_tab.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "config.data_download_config":
            continue
        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []


def test_download_business_logic_stdlib_imports_stay_top_level() -> None:
    path = Path("zui/pages/data_management_page_modules/download_business_logic.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported = {alias.name for alias in node.names}
            if imported.intersection({"traceback"}) and _inside_function(node, parents):
                violations.append(f"{node.lineno}: {sorted(imported)}")
        if isinstance(node, ast.ImportFrom):
            if node.module == "datetime" and _inside_function(node, parents):
                violations.append(f"{node.lineno}: datetime")

    assert violations == []


def test_download_business_logic_stock_pool_factory_import_stays_top_level() -> None:
    path = Path("zui/pages/data_management_page_modules/download_business_logic.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parents = _parent_map(tree)

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "trad_data.stock_pool_factory":
            continue
        if _inside_function(node, parents):
            violations.append(f"{node.lineno}: {node.module}")

    assert violations == []

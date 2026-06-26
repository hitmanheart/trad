"""
文件路径：tests/unit/test_business_logging_entrypoint_governance.py
文件名：test_business_logging_entrypoint_governance.py
文件职责：约束业务层生产代码统一通过 zinfra.logging.get_logger 获取 logger，避免回流到 logging.getLogger 或 log_config 私有入口。
"""

from __future__ import annotations

import ast
from pathlib import Path

BUSINESS_LOGGING_ROOTS = (
    Path("zapi"),
    Path("zservices"),
    Path("zui"),
    Path("strategies"),
    Path("backtest"),
)


def _iter_business_python_files() -> list[Path]:
    files: list[Path] = []
    for root in BUSINESS_LOGGING_ROOTS:
        files.extend(path for path in root.rglob("*.py") if path.is_file())
    return sorted(files)


def test_business_code_does_not_call_stdlib_get_logger_directly() -> None:
    offenders: list[str] = []
    for path in _iter_business_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "getLogger"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logging"
            ):
                offenders.append(f"{path}:{node.lineno}")

    assert offenders == []


def test_business_code_imports_get_logger_from_public_logging_entrypoint() -> None:
    offenders: list[str] = []
    for path in _iter_business_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.module != "zinfra.logging.log_config":
                continue
            imported = {alias.name for alias in node.names}
            if "get_logger" in imported:
                offenders.append(f"{path}:{node.lineno}")

    assert offenders == []

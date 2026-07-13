"""
文件路径：tests/unit/share/test_exception_ssot.py
文件名：test_exception_ssot.py
文件职责：保护异常实现只保留 share SSOT，已退役的 zinfra 与 zcore 导入面不得回流。
"""

from __future__ import annotations

import ast
from pathlib import Path

from share.exceptions import core_exceptions


def test_share_exception_hierarchy_has_a_single_root() -> None:
    assert issubclass(core_exceptions.InfrastructureError, core_exceptions.BaseError)
    assert issubclass(core_exceptions.DataValidationError, core_exceptions.ValidationError)


def test_retired_zinfra_exception_shim_is_not_restored_or_imported() -> None:
    root = Path(__file__).resolve().parents[3]
    assert not (root / "zinfra" / "exceptions.py").exists()
    offenders: list[str] = []
    for directory in ("config", "strategies", "zapi", "zcore", "zinfra", "zservices", "zui"):
        for path in (root / directory).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "zinfra.exceptions":
                    offenders.append(path.relative_to(root).as_posix())
                elif isinstance(node, ast.Import):
                    if any(alias.name == "zinfra.exceptions" for alias in node.names):
                        offenders.append(path.relative_to(root).as_posix())
    assert offenders == []


def test_retired_zcore_kernel_exception_shim_is_not_restored_or_imported() -> None:
    root = Path(__file__).resolve().parents[3]
    assert not (root / "zcore" / "kernel" / "exceptions.py").exists()

    offenders: list[str] = []
    for directory in ("config", "strategies", "zapi", "zcore", "zinfra", "zservices", "zui"):
        for path in (root / directory).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module in {
                    "zcore.kernel.exceptions",
                    "zcore.kernel",
                }:
                    if node.module == "zcore.kernel.exceptions" or any(
                        alias.name == "exceptions" for alias in node.names
                    ):
                        offenders.append(path.relative_to(root).as_posix())
                elif isinstance(node, ast.Import) and any(
                    alias.name == "zcore.kernel.exceptions" for alias in node.names
                ):
                    offenders.append(path.relative_to(root).as_posix())
    assert offenders == []

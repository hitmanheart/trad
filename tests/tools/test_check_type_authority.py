"""
文件路径：tests/tools/test_check_type_authority.py
文件名：test_check_type_authority.py
文件职责：验证核心类型权威路径和明确登记的兼容定义，防止检查器误报或漏报。
"""

import ast
from pathlib import Path

from tools.checks.check_type_authority import (
    check_type_authority,
    iter_python_files,
    should_skip_file,
)

_COMPATIBILITY_MODULES = {
    "config.news.entity_relation_validator",
    "share.types.contracts.data_contracts",
    "share.types.contracts",
}
_COMPATIBILITY_FILES = {
    "config/news/entity_relation_validator.py",
    "share/types/contracts/data_contracts.py",
    "share/types/contracts/__init__.py",
}


def _write_module(root: Path, relative_path: str, class_name: str) -> None:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"class {class_name}: pass\n", encoding="utf-8")


def test_authority_and_registered_compatibility_definitions_pass(tmp_path: Path) -> None:
    _write_module(tmp_path, "share/types/validation_types.py", "ValidationResult")
    _write_module(tmp_path, "zcore/kernel/contracts.py", "DataContract")
    _write_module(tmp_path, "config/news/entity_relation_validator.py", "ValidationResult")
    _write_module(tmp_path, "share/types/contracts/data_contracts.py", "DataContract")

    assert check_type_authority(tmp_path)


def test_unregistered_duplicate_definition_fails(tmp_path: Path) -> None:
    _write_module(tmp_path, "share/types/validation_types.py", "ValidationResult")
    _write_module(tmp_path, "zcore/kernel/contracts.py", "DataContract")
    _write_module(tmp_path, "other/duplicate.py", "DataContract")

    assert not check_type_authority(tmp_path)


def test_compatibility_modules_have_no_production_consumers() -> None:
    root = Path(__file__).resolve().parents[2]
    violations: list[str] = []
    for path in iter_python_files(root):
        if should_skip_file(path, root):
            continue
        relative_path = path.relative_to(root).as_posix()
        if relative_path in _COMPATIBILITY_FILES:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in _COMPATIBILITY_MODULES:
                violations.append(f"{relative_path}:{node.lineno}: from {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in _COMPATIBILITY_MODULES:
                        violations.append(f"{relative_path}:{node.lineno}: import {alias.name}")

    assert violations == []

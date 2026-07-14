"""
文件路径：tests/unit/share/contracts/test_contract_import_governance.py
文件名：test_contract_import_governance.py
文件职责：防止生产代码重新使用 share.contracts 顶层 eager 聚合入口。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_production_code_imports_contract_symbols_from_concrete_modules() -> None:
    root = Path(__file__).resolve().parents[4]
    violations: list[str] = []
    for name in ("share", "zcore", "zinfra", "zservices", "trad_data", "strategies", "zui", "tools"):
        for path in (root / name).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            if any(
                isinstance(node, ast.ImportFrom) and node.module == "share.contracts"
                for node in ast.walk(tree)
            ):
                violations.append(path.relative_to(root).as_posix())

    assert violations == [], f"契约必须从具体子模块导入: {violations}"

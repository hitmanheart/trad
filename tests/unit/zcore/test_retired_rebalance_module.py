"""
文件路径：tests/unit/zcore/test_retired_rebalance_module.py
文件名：test_retired_rebalance_module.py
文件职责：防止已退役且无消费者的 zcore.rebalance 重新进入正式源码。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_retired_rebalance_module_is_not_restored_or_imported() -> None:
    root = Path(__file__).resolve().parents[3]
    assert not (root / "zcore" / "rebalance.py").exists()

    importers: list[str] = []
    for directory in ("config", "strategies", "zapi", "zcore", "zinfra", "zservices", "zui"):
        for path in (root / directory).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "zcore.rebalance":
                    importers.append(path.relative_to(root).as_posix())
                elif isinstance(node, ast.Import) and any(alias.name == "zcore.rebalance" for alias in node.names):
                    importers.append(path.relative_to(root).as_posix())
    assert importers == []

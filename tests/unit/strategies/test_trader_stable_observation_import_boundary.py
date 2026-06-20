"""
文件路径：tests/unit/strategies/test_trader_stable_observation_import_boundary.py
文件名：test_trader_stable_observation_import_boundary.py
文件职责：防止 stable observation 契约反向导入 zservices，避免策略层和服务层边界回流。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_trader_stable_observation_does_not_import_zservices() -> None:
    path = Path("strategies/ai_traders/trader_stable_observation.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            offenders.extend(alias.name for alias in node.names if alias.name == "zservices" or alias.name.startswith("zservices."))
        elif isinstance(node, ast.ImportFrom):
            module = str(node.module or "")
            if module == "zservices" or module.startswith("zservices."):
                offenders.append(module)

    assert offenders == []

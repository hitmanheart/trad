"""
File path: tests/unit/zui/test_trading_plan_page_module_boundary.py
File name: test_trading_plan_page_module_boundary.py
File responsibility: Keep TradingPlanPage submodules on the read-only UI side of the boundary.
"""

from __future__ import annotations

import ast
from pathlib import Path

_FORBIDDEN_MODULE_PREFIXES = (
    "zservices.jobs",
    "zservices.trading.trading_plan_generation",
)


def test_trading_plan_page_submodules_do_not_bypass_ui_read_boundaries() -> None:
    root = Path("zui/pages/trading_plan_page_modules")
    violations: list[str] = []

    for path in sorted(root.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [str(node.module or "")]
            else:
                continue
            for module in modules:
                if module.startswith(_FORBIDDEN_MODULE_PREFIXES):
                    violations.append(f"{path.as_posix()}:{node.lineno}: {module}")

    assert violations == []

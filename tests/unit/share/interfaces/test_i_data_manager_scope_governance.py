"""
文件路径：tests/unit/share/interfaces/test_i_data_manager_scope_governance.py
文件名：test_i_data_manager_scope_governance.py
文件职责：锁定共享 IDataManager 仅供既有指标/策略消费者使用，防止跨层扩散。
"""

from __future__ import annotations

import ast
from pathlib import Path

_ALLOWED_CONSUMERS = {
    "strategies/stock_selector.py",
    "zcore/indicators/cached_indicator_calculator.py",
    "zcore/indicators/indicator_provider.py",
    "zcore/indicators/technical_indicator_calculator.py",
}
_SCAN_ROOTS = ("strategies", "zcore", "zservices", "zinfra", "zui")


def _imports_shared_i_data_manager(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module not in {"share.interfaces", "share.interfaces.i_data_manager"}:
            continue
        if any(alias.name == "IDataManager" for alias in node.names):
            return True
    return False


def test_i_data_manager_consumers_remain_limited_to_indicator_strategy_layer() -> None:
    root = Path(__file__).resolve().parents[4]
    actual = {
        path.relative_to(root).as_posix()
        for scan_root in _SCAN_ROOTS
        for path in (root / scan_root).rglob("*.py")
        if _imports_shared_i_data_manager(path)
    }

    assert actual == _ALLOWED_CONSUMERS, (
        "IDataManager 是指标/策略窄接口；新增消费者应改用 IUnifiedDataManager，"
        f"或先明确其指标层职责。actual={sorted(actual)}"
    )

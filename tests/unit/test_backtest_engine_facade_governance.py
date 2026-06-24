"""
文件路径：tests/unit/test_backtest_engine_facade_governance.py
文件名：test_backtest_engine_facade_governance.py
文件职责：保护 BacktestEngine 只能作为 RealDailyBacktestEngine 的历史兼容薄门面。
"""

from __future__ import annotations

import ast
from pathlib import Path

_FACADE_PATH = Path("backtest/engine/backtest_engine.py")
_DOC_PATH = Path("docs/howto/evaluation_entrypoints.md")


def _load_module_tree(root: Path) -> ast.Module:
    source = (root / _FACADE_PATH).read_text(encoding="utf-8")
    return ast.parse(source)


def test_backtest_engine_facade_has_only_allowed_imports() -> None:
    root = Path(__file__).resolve().parents[2]
    tree = _load_module_tree(root)

    allowed_import_from = {
        "__future__",
        "typing",
        "backtest.engine.real_daily_backtest",
        "share.contracts.evaluation_contracts",
    }
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            offenders.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = str(node.module or "")
            if module not in allowed_import_from:
                offenders.append(module)

    assert not offenders, (
        "BacktestEngine 兼容门面不得新增数据源、指标、调度或业务模块导入；"
        f"offenders={offenders}"
    )


def test_backtest_engine_facade_only_delegates_to_real_daily_engine() -> None:
    root = Path(__file__).resolve().parents[2]
    tree = _load_module_tree(root)

    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    assert [node.name for node in classes] == ["BacktestEngine"]

    cls = classes[0]
    methods = {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}
    assert set(methods) == {"__init__", "run_backtest"}

    init_calls = [
        node
        for node in ast.walk(methods["__init__"])
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "RealDailyBacktestEngine"
    ]
    assert len(init_calls) == 1

    delegate_calls = [
        node
        for node in ast.walk(methods["run_backtest"])
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "run_backtest"
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "_engine"
    ]
    assert len(delegate_calls) == 1

    forbidden_names = {
        "read_csv",
        "read_parquet",
        "load_index_data",
        "load_stock_data",
        "calculate_performance_metrics",
        "evaluate",
    }
    used_forbidden = sorted(
        {
            node.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr in forbidden_names
        }
    )
    assert not used_forbidden, (
        "BacktestEngine 兼容门面不得新增数据读取、指标计算或评估路由逻辑；"
        f"used_forbidden={used_forbidden}"
    )


def test_evaluation_entrypoints_documents_backtest_engine_as_compat_facade() -> None:
    root = Path(__file__).resolve().parents[2]
    text = (root / _DOC_PATH).read_text(encoding="utf-8")

    assert "`backtest/engine/backtest_engine.py`：历史 `BacktestEngine` 类名兼容门面" in text
    assert "`BacktestEngine` **不是**新的正式入口" in text

"""
文件路径：tests/unit/zui/test_trading_plan_read_model.py
文件名：test_trading_plan_read_model.py
文件职责：验证 UI 交易计划只读读模型入口保持薄转发，并防止页面回流直接依赖交易计划生成服务共享模块。
"""

from __future__ import annotations

import ast
from pathlib import Path

from zservices.trading import trading_plan_generation_shared as shared
from zui.services import trading_plan_read_model as read_model


def test_trading_plan_read_model_reexports_shared_plan_file_semantics() -> None:
    assert read_model.FORMAL_BASELINE_PLAN_FILE == shared.FORMAL_BASELINE_PLAN_FILE
    assert read_model.FORMAL_FINAL_PLAN_FILE == shared.FORMAL_FINAL_PLAN_FILE
    assert read_model.describe_workflow_plan_file is shared.describe_workflow_plan_file
    assert read_model.resolve_current_formal_team_plan_path is shared.resolve_current_formal_team_plan_path
    assert read_model.resolve_workflow_visible_formal_team_plan_path is (
        shared.resolve_workflow_visible_formal_team_plan_path
    )


def test_zui_pages_do_not_import_trading_plan_generation_shared_directly() -> None:
    forbidden = "zservices.trading.trading_plan_generation_shared"
    violations: list[str] = []
    for path in sorted(Path("zui/pages").rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        if forbidden not in src:
            continue
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == forbidden:
                        violations.append(f"{path}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module == forbidden:
                violations.append(f"{path}: from {node.module} import ...")

    assert not violations, "zui/pages should use zui.services.trading_plan_read_model:\n" + "\n".join(violations)

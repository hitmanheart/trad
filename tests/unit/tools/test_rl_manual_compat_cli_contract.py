"""
文件路径：tests/unit/tools/test_rl_manual_compat_cli_contract.py
文件名：test_rl_manual_compat_cli_contract.py
文件职责：验证旧 high-budget CLI 兼容壳与当前手工训练入口的最小契约。
"""


import ast
from pathlib import Path

import tools.run_rl_high_budget_training as legacy_high_budget_module
import tools.run_rl_manual_compat_training as manual_compat_module


def test_legacy_high_budget_module_forwards_to_manual_compat_implementation() -> None:
    assert legacy_high_budget_module is manual_compat_module
    assert legacy_high_budget_module.main is manual_compat_module.main


def test_run_rl_manual_compat_training_cli_top_level_functions_stay_allowlisted() -> None:
    path = Path("tools/run_rl_manual_compat_training.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    ]

    assert functions == [
        "_consume_subprocess_text_stream",
        "_publish_high_budget_progress_update",
        "_finalize_stale_high_budget_progress",
        "_build_manual_trader_report_runtime",
        "_build_manual_paired_same_pool_diagnostic_runtime",
        "_build_manual_high_budget_screening_stage_runtime",
        "_summarize_paired_same_pool_diagnostic_batch",
        "_build_paired_same_pool_diagnostic_run_update",
        "_build_pass_trader_reports",
        "_build_trader_report",
        "_build_high_budget_inner_training_command",
        "_run_high_budget_screening_stage",
        "main",
    ]

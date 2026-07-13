"""
文件路径：tests/unit/tools/test_rl_training_test_boundaries.py
文件名：test_rl_training_test_boundaries.py
文件职责：限制 RL CLI 白盒测试的私有访问范围，并阻止旧兼容壳重新成为业务测试入口。
"""

from __future__ import annotations

import ast
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).parents[3]
LEGACY_COMPATIBILITY_TEST = "tests/unit/tools/test_rl_manual_compat_cli_contract.py"
WHITEBOX_IMPORT_BOUNDARIES = {
    "tests/unit/tools/test_rl_manual_compat_progress_lifecycle.py": {
        "tools.run_rl_manual_compat_training",
        "tools.show_rl_training_batch_summary",
        "tools.write_rl_training_handoff",
    },
    "tests/unit/tools/test_rl_manual_compat_registry_candidates.py": {
        "tools.run_rl_manual_compat_training",
        "tools.show_rl_training_batch_summary",
        "tools.write_rl_training_handoff",
    },
    "tests/unit/tools/test_rl_manual_compat_reports.py": {
        "tools.run_rl_manual_compat_training",
        "tools.show_rl_training_batch_summary",
        "tools.write_rl_training_handoff",
    },
    "tests/unit/tools/test_rl_manual_compat_screening_schedule.py": {
        "tools.run_rl_manual_compat_training",
    },
    "tests/unit/tools/test_rl_training_schedule_batch_execution.py": {
        "tools.rl_training_schedule_audit_helpers",
        "tools.run_rl_training_from_schedule",
    },
    "tests/unit/tools/test_rl_training_schedule_commands_preflight.py": {
        "tools.run_rl_training_from_schedule",
    },
}
PRIVATE_ACCESS_CATEGORIES = {
    "compatibility_contract": {LEGACY_COMPATIBILITY_TEST},
    "single_module_whitebox": set(WHITEBOX_IMPORT_BOUNDARIES),
    # 本轮未发现同时具备多个生产消费者和稳定输入输出契约的候选 helper。
    "cross_module_stable_helper": set(),
}


def _module_tree(relative_path: str) -> ast.Module:
    return ast.parse((REPOSITORY_ROOT / relative_path).read_text(encoding="utf-8"))


def _private_import_modules(tree: ast.Module) -> set[str]:
    return {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module is not None
        and any(alias.name.startswith("_") for alias in node.names)
    }


def _legacy_shim_imported(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            alias.name == "tools.run_rl_high_budget_training" for alias in node.names
        ):
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "tools.run_rl_high_budget_training":
            return True
    return False


def test_whitebox_private_imports_are_limited_to_registered_modules() -> None:
    for relative_path, expected_modules in WHITEBOX_IMPORT_BOUNDARIES.items():
        assert _private_import_modules(_module_tree(relative_path)) == expected_modules


def test_private_access_categories_cover_each_registered_test_once() -> None:
    categories = tuple(PRIVATE_ACCESS_CATEGORIES.values())
    all_registered_tests = {LEGACY_COMPATIBILITY_TEST, *WHITEBOX_IMPORT_BOUNDARIES}

    assert set.union(*categories) == all_registered_tests
    assert all(left.isdisjoint(right) for index, left in enumerate(categories) for right in categories[index + 1 :])


def test_legacy_high_budget_shim_is_imported_only_by_compatibility_contract() -> None:
    assert _legacy_shim_imported(_module_tree(LEGACY_COMPATIBILITY_TEST))
    assert all(
        not _legacy_shim_imported(_module_tree(relative_path))
        for relative_path in WHITEBOX_IMPORT_BOUNDARIES
    )

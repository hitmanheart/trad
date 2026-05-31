"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py
文件名：test_trading_plan_generation_shared_plan_file_semantics.py
文件职责：验证交易计划文件名语义 helper 的只读分类与兼容命名保持稳定。
"""

from __future__ import annotations

from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_DEFAULT_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    FORMAL_GOVERNED_DEFAULT_PLAN_FILE,
    _describe_workflow_plan_file,
    _legacy_baseline_plan_file_name_for,
)


def test_describe_workflow_plan_file_prioritizes_formal_three_file_semantics() -> None:
    default_desc = _describe_workflow_plan_file(FORMAL_DEFAULT_PLAN_FILE)
    final_desc = _describe_workflow_plan_file(FORMAL_FINAL_PLAN_FILE)
    baseline_desc = _describe_workflow_plan_file(FORMAL_BASELINE_PLAN_FILE)

    assert default_desc["role"] == "default"
    assert default_desc["sort_priority"] == 0
    assert "当前正式计划" in str(default_desc["display_label"])

    assert final_desc["role"] == "final"
    assert final_desc["sort_priority"] == 1
    assert "盘前修订结果" in str(final_desc["display_label"])

    assert baseline_desc["role"] == "baseline"
    assert baseline_desc["sort_priority"] == 2
    assert "前夜基础计划" in str(baseline_desc["display_label"])


def test_describe_workflow_plan_file_keeps_legacy_and_shadow_roles_distinct() -> None:
    governed_desc = _describe_workflow_plan_file(FORMAL_GOVERNED_DEFAULT_PLAN_FILE)
    legacy_desc = _describe_workflow_plan_file("trading_plan_baseline_stable.json")
    trader_desc = _describe_workflow_plan_file("trading_plan_stable.json")

    assert governed_desc["role"] == "governed_default_shadow"
    assert governed_desc["sort_priority"] == 3

    assert legacy_desc["role"] == "legacy_baseline_backup"
    assert legacy_desc["sort_priority"] == 4
    assert "legacy baseline" in str(legacy_desc["display_label"])

    assert trader_desc["role"] == "per_trader_plan"
    assert trader_desc["sort_priority"] == 5
    assert "per-trader" in str(trader_desc["display_label"])


def test_legacy_baseline_plan_file_name_for_keeps_old_compare_name() -> None:
    assert _legacy_baseline_plan_file_name_for("stable") == "trading_plan_baseline_stable.json"
    assert _legacy_baseline_plan_file_name_for(None) == "trading_plan_baseline_default.json"

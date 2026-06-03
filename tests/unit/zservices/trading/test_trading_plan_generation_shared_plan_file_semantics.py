"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py
文件名：test_trading_plan_generation_shared_plan_file_semantics.py
文件职责：验证交易计划文件名语义 helper 的只读分类与兼容命名保持稳定。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_DEFAULT_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    FORMAL_GOVERNED_DEFAULT_PLAN_FILE,
    FORMAL_GOVERNED_FINAL_PLAN_FILE,
    _describe_workflow_plan_file,
    _resolve_existing_formal_team_plan_path,
)


def test_describe_workflow_plan_file_prioritizes_formal_three_file_semantics() -> None:
    default_desc = _describe_workflow_plan_file(FORMAL_DEFAULT_PLAN_FILE)
    final_desc = _describe_workflow_plan_file(FORMAL_FINAL_PLAN_FILE)
    baseline_desc = _describe_workflow_plan_file(FORMAL_BASELINE_PLAN_FILE)

    assert default_desc["role"] == "formal_default_entry"
    assert default_desc["sort_priority"] == 2
    assert "正式入口" in str(default_desc["display_label"])

    assert final_desc["role"] == "final"
    assert final_desc["sort_priority"] == 0
    assert "当前正式计划" in str(final_desc["display_label"])

    assert baseline_desc["role"] == "baseline"
    assert baseline_desc["sort_priority"] == 1
    assert "前夜基础计划" in str(baseline_desc["display_label"])


def test_describe_workflow_plan_file_keeps_legacy_and_shadow_roles_distinct() -> None:
    governed_desc = _describe_workflow_plan_file(FORMAL_GOVERNED_FINAL_PLAN_FILE)
    legacy_governed_desc = _describe_workflow_plan_file(FORMAL_GOVERNED_DEFAULT_PLAN_FILE)
    legacy_desc = _describe_workflow_plan_file("trading_plan_baseline_stable.json")
    trader_desc = _describe_workflow_plan_file("trading_plan_stable.json")

    assert governed_desc["role"] == "governed_final_shadow"
    assert governed_desc["sort_priority"] == 3

    assert legacy_governed_desc["role"] == "legacy_governed_default_shadow"
    assert legacy_governed_desc["sort_priority"] == 4

    assert legacy_desc["role"] == "legacy_baseline_backup"
    assert legacy_desc["sort_priority"] == 5
    assert "已退役兼容" in str(legacy_desc["display_label"])

    assert trader_desc["role"] == "per_trader_plan"
    assert trader_desc["sort_priority"] == 6
    assert "per-trader" in str(trader_desc["display_label"])


def test_resolve_existing_formal_team_plan_path_prefers_default_entry(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-02"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_FINAL_PLAN_FILE).write_text(json.dumps({"kind": "final"}), encoding="utf-8")
    (plan_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "default"}), encoding="utf-8")
    (plan_dir / FORMAL_BASELINE_PLAN_FILE).write_text(json.dumps({"kind": "baseline"}), encoding="utf-8")

    resolved = _resolve_existing_formal_team_plan_path(plan_dir, include_baseline=True)

    assert resolved is not None
    assert resolved.name == FORMAL_DEFAULT_PLAN_FILE

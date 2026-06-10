"""
文件路径：tests/unit/test_formal_fallback_inventory_cli.py
文件名：test_formal_fallback_inventory_cli.py
文件职责：验证正式链 fallback 清单 CLI 的只读摘要输出。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/formal_fallback_inventory.py")
    spec = importlib.util.spec_from_file_location("formal_fallback_inventory", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_formal_fallback_inventory_cli_prints_summary(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    monkeypatch.setattr(
        module,
        "generate_formal_fallback_inventory",
        lambda **_kwargs: {
            "summary": {
                "surface_count": 2,
                "active_triggered_surface_count": 1,
                "active_triggered_surface_ids": ["order_signal_meta_budget_fallback"],
                "priority_counts": {"P0_replace_with_data_quality_fix": 1},
                "policy_counts": {"retire_candidate": 1},
                "retire_first_surface_ids": ["order_signal_meta_budget_fallback"],
            },
            "artifacts": {"last": "runtime_data/formal_fallback_inventory_last.json"},
            "surfaces": [
                {
                    "surface_id": "order_signal_meta_budget_fallback",
                    "retirement_priority": "P0_replace_with_data_quality_fix",
                    "formal_behavior_impact": "orders",
                    "current_runtime_triggered": True,
                    "current_runtime_evidence_count": 1,
                    "recommendation": "修正 live seat budget。",
                    "retirement_condition": "fallback_count=0。",
                },
                {
                    "surface_id": "rl_serving_rule_fallback_blocked",
                    "retirement_priority": "KEEP_FAIL_CLOSED",
                    "formal_behavior_impact": "selection",
                    "current_runtime_triggered": False,
                    "current_runtime_evidence_count": 0,
                    "recommendation": "保留。",
                    "retirement_condition": "不退役。",
                },
            ],
        },
    )

    code = module.main(["--no-write"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "formal_fallback_inventory ok" in captured
    assert "active_triggered_surface_count 1" in captured
    assert "order_signal_meta_budget_fallback" in captured
    assert "P0_replace_with_data_quality_fix order_signal_meta_budget_fallback" in captured

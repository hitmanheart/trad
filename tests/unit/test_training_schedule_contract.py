"""
文件路径：tests/unit/test_training_schedule_contract.py
文件名：test_training_schedule_contract.py
文件职责：验证正式训练 schedule 的关键业务契约，防止 `stable` 常规训练静默恢复自动 shadow reset。
"""

from __future__ import annotations

import json
from pathlib import Path


def test_stable_schedule_disables_auto_shadow_reset_by_default() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    stable = schedule.get("stable") if isinstance(schedule, dict) else {}
    assert isinstance(stable, dict)
    assert bool(stable.get("shadow_reset_enabled")) is False


def test_all_regular_traders_disable_auto_shadow_reset_by_default() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert bool(node.get("shadow_reset_enabled")) is False


def test_all_regular_traders_keep_vector_env_disabled_by_default() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert bool(node.get("vector_env_enabled")) is False
        assert str(node.get("vector_env_backend") or "") == "dummy"
        assert int(node.get("vector_env_num_envs") or 0) == 1
        assert str(node.get("vector_env_mode") or "") == "disabled"


def test_regular_trader_turnover_penalty_defaults_keep_fee_governance_ladder() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    expected_turnover_penalty = {
        "stable": 0.0005,
        "trend": 0.00035,
        "opportunistic": 0.00018,
        "explorer": 0.00009,
    }
    last_coef = None
    for trader, expected in expected_turnover_penalty.items():
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        actual = float(node.get("turnover_penalty_coef") or 0.0)
        assert actual == expected, f"{trader} turnover_penalty_coef drifted: {actual} != {expected}"
        assert float(node.get("invalid_action_penalty") or 0.0) == 0.001
        if last_coef is not None:
            assert actual < last_coef, f"fee governance ladder should stay descending by style risk: {trader}"
        last_coef = actual

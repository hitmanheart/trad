"""
文件路径：tests/unit/test_training_schedule_contract.py
文件名：test_training_schedule_contract.py
文件职责：验证正式训练 schedule 的关键业务契约，防止常规训练静默恢复自动 shadow reset。
"""

from __future__ import annotations

import json
from pathlib import Path


def test_regular_schedule_does_not_carry_shadow_reset_switches() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    retired_keys = {
        "shadow_reset_enabled",
        "shadow_reset_min_spacing_runs",
        "shadow_reset_trigger_no_promotion_streak",
        "shadow_reset_trigger_regression_streak",
        "shadow_reset_trigger_quality_fail_streak",
        "shadow_reset_trigger_fine_symbol_overlap_min",
        "shadow_reset_stage1_timesteps",
        "shadow_reset_stage2_timesteps",
    }
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert retired_keys.isdisjoint(node), f"{trader} regular schedule must not carry shadow reset switches"


def test_regular_schedule_does_not_carry_vector_env_switches() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    retired_keys = {
        "vector_env_enabled",
        "vector_env_backend",
        "vector_env_num_envs",
        "vector_env_mode",
    }
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert retired_keys.isdisjoint(node), f"{trader} regular schedule must not carry vector env switches"


def test_regular_trader_turnover_penalty_defaults_keep_fee_governance_ladder() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    expected_turnover_penalty = {
        "stable": 0.0006,
        "trend": 0.00035,
        "opportunistic": 0.00022,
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


def test_regular_schedule_uses_approved_reward_candidate_packs_for_all_four_traders() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    expected = {
        "stable": "stable_reward_regression_v2",
        "trend": "trend_reward_regression_v1",
        "opportunistic": "opportunistic_reward_regression_v2a1",
        "explorer": "explorer_reward_regression_v1_1",
    }
    for trader, pack_id in expected.items():
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert str(node.get("optimization_lane") or "") == "reward_candidate"
        assert str(node.get("optimization_pack_id") or "") == pack_id


def test_regular_schedule_lets_trend_and_explorer_ent_coef_come_from_pack_only() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("trend", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        algo_overrides = node.get("algo_overrides")
        if algo_overrides is None:
            continue
        assert isinstance(algo_overrides, dict)
        assert "ent_coef" not in algo_overrides, f"{trader} ent_coef should come from reward pack, not schedule override"


def test_regular_schedule_keeps_stable_and_opportunistic_alignment_controls() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    stable = schedule.get("stable") if isinstance(schedule, dict) else {}
    opportunistic = schedule.get("opportunistic") if isinstance(schedule, dict) else {}
    assert isinstance(stable, dict)
    assert isinstance(opportunistic, dict)

    stable_algo = stable.get("algo_overrides")
    assert isinstance(stable_algo, dict)
    assert float(stable_algo.get("ent_coef") or 0.0) == 0.0035
    assert float(stable.get("continue_stage2_scale") or 0.0) == 0.95
    assert float(stable.get("continue_lr_scale") or 0.0) == 0.20

    opportunistic_algo = opportunistic.get("algo_overrides")
    assert isinstance(opportunistic_algo, dict)
    assert float(opportunistic_algo.get("ent_coef") or 0.0) == 0.011
    assert float(opportunistic.get("continue_stage2_scale") or 0.0) == 0.8
    assert float(opportunistic.get("continue_lr_scale") or 0.0) == 0.26


def test_regular_schedule_uses_approved_weekly_training_budget_and_eval_episodes() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert int(node.get("stage1_timesteps") or 0) == 400000
        assert int(node.get("stage2_timesteps") or 0) == 160000
        assert int(node.get("eval_episodes") or 0) == 25

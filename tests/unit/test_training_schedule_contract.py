"""
文件路径：tests/unit/test_training_schedule_contract.py
文件名：test_training_schedule_contract.py
文件职责：验证正式训练 schedule 的关键业务契约，防止常规训练静默恢复自动 shadow reset。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from share.contracts.model_version_contracts import get_formal_rl_observation_schema_version
from zservices.training.rl_training_runtime import _ALGO_OVERRIDE_ALLOWED_KEYS, _select_algo
from zservices.training.rl_training_runtime_data import _build_curriculum_window_plan
from zservices.training.rl_training_runtime_metadata import (
    _apply_reward_candidate_pack_overrides,
    _resolve_fine_selection_policy,
)
from zservices.training.rl_training_runtime_promotion import _resolve_compare_config
from zservices.training.rl_training_runtime_reward_shaping_helpers import build_reward_candidate_shaping
from zservices.training.rl_training_runtime_schedule import build_training_repeat_plan


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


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


def test_regular_schedule_disables_automatic_rl_training_by_default() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert node.get("enabled") is False, f"{trader} automatic RL training must stay disabled by default"


def test_regular_schedule_uses_trader_aware_formal_observation_schema() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert node.get("observation_schema_version") == get_formal_rl_observation_schema_version(trader)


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
        "trend": 0.00045,
        "opportunistic": 0.00022,
        "explorer": 0.00018,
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
        "stable": "stable_short_horizon_capture_candidate_v1",
        "trend": "trend_cross_sectional_excess_reward_candidate_v1",
        "opportunistic": "opportunistic_reward_regression_v2a1",
        "explorer": "explorer_reward_regression_v1_2",
    }
    for trader, pack_id in expected.items():
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        assert str(node.get("optimization_lane") or "") == "reward_candidate"
        assert str(node.get("optimization_pack_id") or "") == pack_id


def test_explorer_schedule_keeps_current_incumbent_style_controls() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    explorer = schedule.get("explorer") if isinstance(schedule, dict) else {}
    assert isinstance(explorer, dict)
    assert int(explorer.get("preferred_holding_count_min") or 0) == 6
    assert int(explorer.get("preferred_holding_count_max") or 0) == 7
    assert float(explorer.get("risk_pressure_reward_scale") or 0.0) == 0.0
    assert float(explorer.get("fine_selection_priority_ratio") or 0.0) == 0.3


def test_stable_schedule_keeps_current_incumbent_reward_controls() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    stable = schedule.get("stable") if isinstance(schedule, dict) else {}
    assert isinstance(stable, dict)
    reward = _require_object(stable.get("reward_shaping_config"))
    assert set(reward) == {
        "enabled",
        "multi_horizon_return_weights",
        "retrace_penalty_coef",
        "extension_gate",
        "early_peak_decay_guard",
    }
    assert reward["multi_horizon_return_weights"] == {
        "h5": 0.20,
        "h10": 0.50,
        "h20": 0.30,
        "h60": 0.0,
    }


def test_regular_schedule_duplicate_pack_fields_match_runtime_pack_values() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        before = copy.deepcopy(node)
        after = copy.deepcopy(node)

        result = _apply_reward_candidate_pack_overrides(meta=after, trader_type=trader)

        assert result["status"] == "applied"
        before_reward = _require_object(before.get("reward_shaping_config"))
        after_reward = _require_object(after.get("reward_shaping_config"))
        for key in result.get("applied_reward_shaping_keys") or []:
            if key in before_reward:
                assert before_reward[key] == after_reward[key], (
                    f"{trader} schedule reward field {key} conflicts with "
                    f"pack {node.get('optimization_pack_id')}"
                )

        before_algo = _require_object(before.get("algo_overrides") or {})
        after_algo = _require_object(after.get("algo_overrides") or {})
        for key in result.get("applied_algo_override_keys") or []:
            if key in before_algo:
                assert before_algo[key] == after_algo[key], (
                    f"{trader} schedule algo field {key} conflicts with "
                    f"pack {node.get('optimization_pack_id')}"
                )


def test_regular_schedule_reward_reversal_penalty_keys_are_consumed_by_helper() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    supported_reversal_keys = {"false_repair_penalty", "false_breakout_penalty"}
    expected_reversal_keys = {
        "stable": set(),
        "trend": {"false_breakout_penalty"},
        "opportunistic": {"false_breakout_penalty"},
        "explorer": {"false_repair_penalty"},
    }
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        reward_cfg = node.get("reward_shaping_config")
        assert isinstance(reward_cfg, dict)
        present = supported_reversal_keys.intersection(reward_cfg)
        assert present == expected_reversal_keys[trader]

    explorer_cfg = schedule["explorer"]["reward_shaping_config"]

    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float:
        del symbol, current_step
        return 12.0 if horizon_days in {5, 10, 20} else 10.0

    out = build_reward_candidate_shaping(
        reward_shaping_config=explorer_cfg,
        current_step=1,
        symbol_views=[
            {
                "symbol": "000001.SZ",
                "shares": 100.0,
                "current_price": 10.0,
                "pnl_ratio": 0.10,
                "take_profit_progress_ratio": 0.0,
            }
        ],
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    components = _require_object(out.get("components"))
    assert float(_require_number(components.get("false_reversal_penalty"))) > 0.0


def test_regular_schedule_algo_overrides_are_supported_by_formal_runtime() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    supported_algo_override_keys = set(_ALGO_OVERRIDE_ALLOWED_KEYS)
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        algo_overrides = node.get("algo_overrides")
        if algo_overrides is None:
            continue
        assert isinstance(algo_overrides, dict)
        unknown_keys = sorted(set(str(k) for k in algo_overrides) - supported_algo_override_keys)
        assert unknown_keys == [], f"{trader} algo_overrides has unsupported keys: {unknown_keys}"


def test_regular_schedule_algo_overrides_are_effective_in_formal_runtime() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        algo_overrides = node.get("algo_overrides")
        if algo_overrides is None:
            continue
        assert isinstance(algo_overrides, dict)

        meta: dict[str, object] = {"algo_overrides": _require_object(algo_overrides)}
        _algo_cls, _algo_cfg = _select_algo(trader, meta=meta)
        contract = meta.get("algo_override_contract")
        assert isinstance(contract, dict)
        assert contract.get("rejected_overrides") == {}, f"{trader} algo_overrides rejected by runtime"
        effective = meta.get("algo_overrides_effective")
        assert isinstance(effective, dict)
        assert set(effective) == set(algo_overrides), f"{trader} algo_overrides were not fully effective"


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


def test_regular_schedule_repeat_runs_are_consumed_by_repeat_plan() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)

        smoke_plan = build_training_repeat_plan(
            trader_type=trader,
            mode="smoke",
            base_seed=100,
            metadata=node,
            repeat_group_id=f"contract:{trader}:smoke",
        )
        formal_plan = build_training_repeat_plan(
            trader_type=trader,
            mode="formal",
            base_seed=100,
            metadata=node,
            repeat_group_id=f"contract:{trader}:formal",
        )

        assert len(smoke_plan) == int(node.get("smoke_repeat_runs") or 0)
        assert len(formal_plan) == int(node.get("formal_repeat_runs") or 0)
        assert _require_int(formal_plan[1].get("seed")) - _require_int(formal_plan[0].get("seed")) == int(
            node.get("repeat_seed_stride") or 0
        )


def test_regular_schedule_fine_selection_fields_are_consumed_by_policy_helper() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)
        max_fine = int(node.get("max_fine_symbols") or 0)

        policy = _resolve_fine_selection_policy(
            trader_type=trader,
            meta=node,
            max_loaded=max_fine,
        )

        assert str(policy.get("mode") or "") == str(node.get("fine_selection_priority_mode") or "")
        assert float(policy.get("priority_ratio") or 0.0) == float(node.get("fine_selection_priority_ratio") or 0.0)
        assert int(policy.get("min_ordered_count") or 0) == int(node.get("fine_selection_min_ordered_count") or 0)
        assert bool(policy.get("backfill_shuffle")) is bool(node.get("fine_selection_backfill_shuffle"))
        assert bool(policy.get("preserve_candidate_order")) is True
        assert int(policy.get("ordered_prefix_target") or 0) >= int(node.get("fine_selection_min_ordered_count") or 0)


def test_regular_schedule_compare_thresholds_are_consumed_by_promotion_config() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)

        compare_cfg = _resolve_compare_config(node)

        assert float(_require_number(compare_cfg.get("min_improvement_threshold"))) == float(
            node.get("min_improvement_threshold") or 0.0
        )
        assert float(_require_number(compare_cfg.get("max_drawdown_degrade_tolerance"))) == float(
            node.get("max_drawdown_degrade_tolerance") or 0.0
        )
        assert float(_require_number(compare_cfg.get("turnover_cost_degrade_tolerance"))) == float(
            node.get("turnover_cost_degrade_tolerance") or 0.0
        )
        assert _require_object(compare_cfg.get("weights")) == _require_object(node.get("compare_score_weights"))


def test_regular_schedule_curriculum_windows_are_consumed_by_window_plan() -> None:
    schedule = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))

    for trader in ("stable", "trend", "opportunistic", "explorer"):
        node = schedule.get(trader) if isinstance(schedule, dict) else {}
        assert isinstance(node, dict)

        plan = _build_curriculum_window_plan(
            meta=node,
            window_days=int(node.get("window_days") or 0),
            min_rows_required=int(node.get("min_rows_required") or 0),
        )

        assert _require_int(plan.get("long_cycle_window_days")) == int(node.get("window_days") or 0)
        assert _require_int(plan.get("recent_adaptation_window_days")) == int(
            node.get("recent_adaptation_window_days") or 0
        )
        assert _require_int(plan.get("current_market_window_days")) == int(node.get("current_market_window_days") or 0)

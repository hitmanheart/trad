"""
Path: tests/zservices/training/test_rl_training_runtime_env.py
File: test_rl_training_runtime_env.py
Role: environment, action-space, and execution-summary coverage for trader RL training runtime
"""

from __future__ import annotations

import json
from typing import cast

import numpy as np
import pandas as pd
import pytest
from gymnasium import spaces
from stable_baselines3.common.base_class import BaseAlgorithm

import zservices.training.rl_training_runtime as rl_runtime
import zservices.training.rl_training_runtime_env as runtime_env_mod
import zservices.training.rl_training_runtime_helpers as runtime_helpers
import zservices.training.rl_training_runtime_seat_env as seat_env_mod

# ruff: noqa: F403,F405
from tests.zservices.rl_training_runtime_test_support import *
from tests.zservices.training.rl_training_runtime_env_test_helpers import (
    build_env_market_frame,
    build_single_symbol_env,
)
from zservices.training.rl_training_runtime import (
    _build_action_space_identity,
    _build_latest_seat_shadow_observation,
    _SeatPortfolioEnv,
)
from zservices.training.rl_training_runtime_env import EnvFactoryConfig, TrainingGymEnv
from zservices.training.rl_training_runtime_reward_shaping_helpers import build_reward_candidate_shaping
from zservices.training.rl_training_runtime_step_helpers import _float_or_default, _int_or_default
from zservices.training.rl_training_runtime_tradability_helpers import (
    build_tradability_market_facts,
    build_tradability_market_snapshot,
)


def _as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _as_int(value: object) -> int:
    assert isinstance(value, int | float | str | bytes | bytearray)
    return int(value)


def _as_float(value: object) -> float:
    assert isinstance(value, int | float | str | bytes | bytearray)
    return float(value)


def _require_timestamp(value: pd.Timestamp | None) -> pd.Timestamp:
    assert value is not None
    return value


def _require_multi_discrete(space: spaces.Space) -> spaces.MultiDiscrete:
    assert isinstance(space, spaces.MultiDiscrete)
    return space


def _require_box(space: spaces.Space) -> spaces.Box:
    assert isinstance(space, spaces.Box)
    return space


@pytest.mark.parametrize(
    ("value", "expected_float", "expected_int"),
    [
        (3, 3.0, 3),
        (3.75, 3.75, 3),
        (np.int64(7), 7.0, 7),
        (np.float32(2.5), 2.5, 2),
        ("4", 4.0, 4),
        (b"5", 5.0, 5),
    ],
)
def test_step_helper_numeric_fast_paths_preserve_conversion_semantics(
    value: object,
    expected_float: float,
    expected_int: int,
) -> None:
    assert _float_or_default(value) == pytest.approx(expected_float)
    assert _int_or_default(value) == expected_int


def test_step_helper_float_fast_path_preserves_decimal_text_conversion() -> None:
    assert _float_or_default("4.25") == pytest.approx(4.25)


def test_seat_portfolio_env_net_fee_reward_subtracts_rate_only_fee() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )

    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    assert _as_list(info.get("symbols") or []) == ["000001.SZ"]
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([1], dtype=int))

    trades = [t for t in _as_list(step_info.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert len(trades) == 1
    executed_value = _as_float(trades[0].get("value") or 0.0)
    expected_fee = max(executed_value * 0.00018, 5.0)
    assert str(step_info.get("fee_reward_model") or "") == "broker_min5_v1"
    assert abs(_as_float(step_info.get("estimated_fee_value") or 0.0) - expected_fee) < 1e-9
    assert abs(_as_float(step_info.get("estimated_fee_ratio") or 0.0) - (expected_fee / 10_000.0)) < 1e-12
    assert abs(float(reward) - (-(expected_fee / 10_000.0))) < 1e-12


def test_seat_portfolio_env_log_return_reward_is_zero_when_value_unchanged() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return",
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))

    assert _as_list(info.get("trades") or []) == []
    assert _as_int(info.get("invalid_action_count") or 0) == 0
    assert abs(_as_float(info.get("turnover_value") or 0.0)) < 1e-12
    assert abs(float(reward)) < 1e-12


def test_learning_env_forces_minimal_step_info_without_exposing_a_schedule_switch() -> None:
    captured: dict[str, object] = {}

    def _fake_instantiate_env(_config: EnvFactoryConfig) -> TrainingGymEnv:
        return build_single_symbol_env(build_env_market_frame(close=[10.0] * 60))

    def _fake_build_training_env(**kwargs: object) -> TrainingGymEnv:
        captured.update(kwargs)
        return build_single_symbol_env(build_env_market_frame(close=[10.0] * 60))

    out = runtime_env_mod._build_learning_env(
        vector_env_config={"enabled_effective": False},
        instantiate_env_from_factory_config_fn=_fake_instantiate_env,
        build_training_env_fn=_fake_build_training_env,
        seed=17,
        emit_step_info=True,
    )

    assert out is not None
    assert captured["emit_step_info"] is False
    assert isinstance(out, _SeatPortfolioEnv)
    assert out._frozen_runtime_risk_state is not None
    assert out._frozen_training_market_env_labels is not None


def test_seat_portfolio_env_frozen_training_risk_snapshot_preserves_dynamics(monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np

    class _CountingRiskManager:
        def __init__(self) -> None:
            self.asset_specific_risk: dict[str, object] = {}
            self.config: dict[str, object] = {
                "max_position_size": 0.2,
                "stop_loss_threshold": 0.06,
                "take_profit_threshold": 0.15,
            }
            self.calls = 0

        def get_trader_risk_params(self, _trader_id: str) -> dict[str, object]:
            self.calls += 1
            return dict(self.config)

    df = build_env_market_frame(close=np.linspace(10.0, 11.0, 60))
    normal_risk = _CountingRiskManager()
    frozen_risk = _CountingRiskManager()
    normal_env = build_single_symbol_env(df, seed=17, risk_manager=normal_risk, emit_step_info=False)
    frozen_env = build_single_symbol_env(df, seed=17, risk_manager=frozen_risk, emit_step_info=False)
    frozen_env.freeze_training_runtime_risk_snapshot()
    frozen_calls_after_snapshot = int(frozen_risk.calls)
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    normal_obs, _ = normal_env.reset(seed=17, options=fixed_symbols)
    frozen_obs, _ = frozen_env.reset(seed=17, options=fixed_symbols)
    np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)

    for _ in range(32):
        normal_obs, normal_reward, normal_done, normal_truncated, _normal_info = normal_env.step(np.asarray([1], dtype=int))
        frozen_obs, frozen_reward, frozen_done, frozen_truncated, _frozen_info = frozen_env.step(np.asarray([1], dtype=int))
        np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)
        assert float(normal_reward) == float(frozen_reward)
        assert bool(normal_done) is bool(frozen_done)
        assert bool(normal_truncated) is bool(frozen_truncated)
        if normal_done or normal_truncated:
            break

    assert int(frozen_risk.calls) == frozen_calls_after_snapshot
    assert int(normal_risk.calls) > int(frozen_risk.calls)

    frozen_symbol_env = frozen_env._get_or_create_symbol_env("000001.SZ")
    frozen_meta_before = runtime_helpers._extract_runtime_risk_meta_from_env(frozen_symbol_env)

    def _unexpected_runtime_meta_rebuild(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("frozen_learning_risk_meta_must_not_rebuild")

    monkeypatch.setattr(runtime_helpers, "_build_runtime_risk_metadata_view", _unexpected_runtime_meta_rebuild)
    frozen_meta_after = runtime_helpers._extract_runtime_risk_meta_from_env(frozen_symbol_env)
    assert frozen_meta_after == frozen_meta_before
    frozen_meta_after["max_position_size"] = 0.0
    assert runtime_helpers._extract_runtime_risk_meta_from_env(frozen_symbol_env) == frozen_meta_before


def test_seat_portfolio_env_frozen_training_market_env_labels_preserve_dynamics() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 11.0, 60))
    df["market_env_prob_trend_up"] = np.where(np.arange(len(df.index)) % 2 == 0, 0.8, 0.1)
    df["market_env_prob_trend_down"] = np.where(np.arange(len(df.index)) % 2 == 0, 0.1, 0.8)
    normal_env = build_single_symbol_env(df, seed=17, emit_step_info=False)
    frozen_env = build_single_symbol_env(df, seed=17, emit_step_info=False)
    frozen_env.freeze_training_market_env_label_snapshot()
    assert frozen_env._frozen_training_market_env_labels is not None
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    normal_obs, _ = normal_env.reset(seed=17, options=fixed_symbols)
    frozen_obs, _ = frozen_env.reset(seed=17, options=fixed_symbols)
    np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)

    for _ in range(32):
        normal_obs, normal_reward, normal_done, normal_truncated, normal_info = normal_env.step(
            np.asarray([4], dtype=int)
        )
        frozen_obs, frozen_reward, frozen_done, frozen_truncated, frozen_info = frozen_env.step(
            np.asarray([4], dtype=int)
        )
        np.testing.assert_allclose(normal_obs, frozen_obs, rtol=0.0, atol=0.0)
        assert float(normal_reward) == float(frozen_reward)
        assert bool(normal_done) is bool(frozen_done)
        assert bool(normal_truncated) is bool(frozen_truncated)
        assert normal_info == frozen_info
        if normal_done or normal_truncated:
            break


def test_seat_portfolio_env_minimal_step_info_preserves_episode_dynamics() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 11.0, 60))
    full_env = build_single_symbol_env(df, seed=17, emit_step_info=True)
    learning_env = build_single_symbol_env(df, seed=17, emit_step_info=False)
    fixed_symbols: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    full_obs, _ = full_env.reset(seed=17, options=fixed_symbols)
    learning_obs, _ = learning_env.reset(seed=17, options=fixed_symbols)
    np.testing.assert_allclose(full_obs, learning_obs, rtol=0.0, atol=0.0)

    action = np.asarray([1], dtype=int)
    terminal_full_info: dict[str, object] | None = None
    terminal_learning_info: dict[str, object] | None = None
    for _ in range(64):
        full_obs, full_reward, full_done, full_truncated, full_info = full_env.step(action)
        learning_obs, learning_reward, learning_done, learning_truncated, learning_info = learning_env.step(action)
        np.testing.assert_allclose(full_obs, learning_obs, rtol=0.0, atol=0.0)
        assert float(full_reward) == float(learning_reward)
        assert bool(full_done) is bool(learning_done)
        assert bool(full_truncated) is bool(learning_truncated)
        if not full_done:
            assert learning_info == {}
            assert "trades" in full_info
            continue
        terminal_full_info = _as_dict(full_info)
        terminal_learning_info = _as_dict(learning_info)
        break

    assert terminal_full_info is not None
    assert terminal_learning_info is not None
    assert "trades" in terminal_full_info
    assert set(terminal_learning_info) == {"episode_metrics"}
    assert terminal_learning_info["episode_metrics"] == terminal_full_info["episode_metrics"]


def test_seat_portfolio_env_turnover_penalty_scales_with_executed_value() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return",
        turnover_penalty_coef=0.5,
        invalid_action_penalty=0.0,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs, reward, _terminated, _truncated, info = env.step(np.asarray([1], dtype=int))

    turnover_value = _as_float(info.get("turnover_value") or 0.0)
    assert turnover_value > 0.0
    assert abs(float(reward) - (-(0.5 * turnover_value / 10_000.0))) < 1e-12


def test_seat_portfolio_env_applies_light_holding_count_penalty_and_records_summary() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(60, 10.0))
    env = build_single_symbol_env(
        df,
        reward_mode="log_return",
        preferred_holding_count_min=1,
        preferred_holding_count_max=1,
        holding_count_penalty_coef=0.01,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([0], dtype=int))

    summary = _as_dict(step_info.get("holding_style_summary") or {})
    assert summary["band_status"] == "below_min"
    assert summary["current_holding_count"] == 0
    assert summary["holding_count_distance"] == 1
    assert abs(_as_float(step_info.get("holding_count_penalty") or 0.0) - 0.01) < 1e-9
    reconstructed_reward = (
        _as_float(step_info.get("market_return_reward") or 0.0)
        - _as_float(step_info.get("fee_reward_penalty") or 0.0)
        - _as_float(step_info.get("turnover_reward_penalty") or 0.0)
        - _as_float(step_info.get("invalid_action_reward_penalty") or 0.0)
        + _as_float(step_info.get("risk_pressure_reward_adjustment") or 0.0)
        + _as_float(step_info.get("reward_candidate_reward_adjustment") or 0.0)
        - _as_float(step_info.get("holding_count_penalty") or 0.0)
    )
    assert abs(float(reward) - reconstructed_reward) < 1e-12
    assert float(reward) < 0.0


def test_seat_portfolio_env_reports_reward_candidate_shaping_details() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0] * 25 + [10.8] * 10 + [11.2] * 10 + [10.9] * 35, dtype=float))
    env = build_single_symbol_env(
        df,
        trader_id="opportunistic_rl_trainer",
        reward_mode="log_return",
        reward_shaping_config={
            "enabled": True,
            "pack_id": "opportunistic_reward_regression_v1",
            "multi_horizon_return_weights": {"h5": 0.4, "h10": 0.45, "h20": 0.15},
            "retrace_penalty_coef": 0.35,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.0,
                "min_take_profit_progress_ratio": 0.0,
                "max_retrace_from_peak_ratio": 1.0,
                "bonus": 0.01,
            },
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.0,
                "min_drawdown_from_peak_ratio": 0.0,
                "penalty": 0.0,
            },
        },
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs1, _reward1, _terminated1, _truncated1, _info1 = env.step(np.asarray([1], dtype=int))
    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([1], dtype=int))

    shaping = _as_dict(info2.get("reward_candidate_shaping") or {})
    components = _as_dict(shaping.get("components") or {})
    assert bool(shaping.get("enabled")) is True
    assert str(shaping.get("pack_id") or "") == "opportunistic_reward_regression_v1"
    assert _as_float(info2.get("reward_candidate_reward_adjustment") or 0.0) != 0.0
    assert _as_float(components.get("multi_horizon_return") or 0.0) != 0.0
    horizon_sum = sum(
        _as_float(components.get(key) or 0.0)
        for key in ("multi_horizon_return_h5", "multi_horizon_return_h10", "multi_horizon_return_h20", "multi_horizon_return_h60")
    )
    assert abs(_as_float(components.get("multi_horizon_return") or 0.0) - horizon_sum) < 1e-12
    per_symbol = _as_dict(_as_list(shaping.get("per_symbol") or [])[0])
    assert per_symbol["slot_action_kind"] in {"buy", "hold"}
    assert "current_pnl_ratio" in per_symbol
    assert "take_profit_progress_ratio" in per_symbol
    assert float(reward2) != 0.0


def test_reward_candidate_strict_peak_maturity_skips_incomplete_weighted_horizons() -> None:
    def _lookup_future_price_fn(
        *, symbol: str, current_step: int, horizon_days: int
    ) -> float | None:
        del symbol, current_step
        return {5: 12.0, 10: 11.0}.get(horizon_days)

    views = [
        {
            "symbol": "000001.SZ",
            "shares": 100.0,
            "current_price": 10.0,
            "pnl_ratio": 0.10,
            "take_profit_progress_ratio": 0.5,
        }
    ]
    base_config = {
        "enabled": True,
        "multi_horizon_return_weights": {"h5": 0.25, "h10": 0.60, "h20": 0.15},
        "retrace_penalty_coef": 0.34,
        "extension_gate": {
            "min_unrealized_pnl_ratio": 0.0,
            "min_take_profit_progress_ratio": 0.0,
            "max_retrace_from_peak_ratio": 1.0,
            "bonus": 0.01,
        },
    }
    legacy = build_reward_candidate_shaping(
        reward_shaping_config=base_config,
        current_step=0,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    strict_config = dict(base_config)
    strict_config["future_peak_maturity_mode"] = "strict_weighted_horizons_v1"
    strict = build_reward_candidate_shaping(
        reward_shaping_config=strict_config,
        current_step=0,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    legacy_row = _as_dict(_as_list(legacy["per_symbol"])[0])
    strict_row = _as_dict(_as_list(strict["per_symbol"])[0])
    assert legacy_row["peak_retrace_maturity_status"] == "mature"
    assert _as_float(legacy_row["retrace_penalty"]) > 0.0
    assert strict_row["peak_retrace_maturity_status"] == "insufficient_future_horizon"
    assert strict_row["peak_retrace_missing_horizons"] == ["h20"]
    assert _as_float(strict_row["retrace_penalty"]) == 0.0
    assert _as_float(strict_row["extension_bonus"]) == 0.0


def test_eval_reward_decomposition_reports_early_peak_event_facts() -> None:
    from zservices.training.rl_training_runtime_eval import (
        _build_eval_reward_step_decomposition,
        _build_eval_reward_step_state,
        _record_eval_reward_step_decomposition,
    )

    state = _build_eval_reward_step_state()
    _record_eval_reward_step_decomposition(
        reward_step_state=state,
        info={
            "market_return_reward": 0.001,
            "fee_reward_penalty": 0.0,
            "turnover_reward_penalty": 0.0,
            "invalid_action_reward_penalty": 0.0,
            "risk_pressure_reward_adjustment": 0.0,
            "reward_candidate_reward_adjustment": -0.02,
            "holding_count_penalty": 0.0,
            "reward_candidate_shaping": {
                "components": {"early_peak_decay_penalty": 0.01},
                "per_symbol": [
                    {
                        "slot_action_kind": "hold",
                        "current_pnl_ratio": 0.03,
                        "early_peak_decay_penalty": 0.02,
                    },
                    {
                        "slot_action_kind": "sell",
                        "current_pnl_ratio": -0.01,
                        "early_peak_decay_penalty": 0.02,
                    },
                    {
                        "slot_action_kind": "hold",
                        "current_pnl_ratio": 0.0,
                        "early_peak_decay_penalty": 0.0,
                    },
                ],
            },
        },
        reward_value=-0.019,
    )

    out = _build_eval_reward_step_decomposition(state)
    events = _as_dict(out.get("reward_candidate_event_diagnostics") or {})
    assert events["status"] == "ready"
    assert events["active_symbol_observation_count"] == 3
    assert events["early_peak_decay_trigger_count"] == 2
    assert abs(_as_float(events["early_peak_decay_trigger_rate"]) - (2.0 / 3.0)) < 1e-12
    assert abs(_as_float(events["early_peak_decay_trigger_current_pnl_mean"]) - 0.01) < 1e-12
    assert events["early_peak_decay_trigger_current_pnl_positive_count"] == 1
    assert events["early_peak_decay_trigger_current_pnl_negative_count"] == 1
    assert events["early_peak_decay_trigger_current_pnl_flat_count"] == 0
    assert events["early_peak_decay_trigger_action_kind_counts"] == {
        "hold": 1,
        "sell": 1,
    }


def test_seat_portfolio_env_switches_new_entry_to_default_horizon_profile() -> None:
    import numpy as np

    df = build_env_market_frame(
        close=np.asarray([10.0] * 25 + [10.5] * 5 + [11.0] * 15 + [11.5] * 40, dtype=float)
    )
    env = build_single_symbol_env(
        df,
        trader_id="trend_rl_trainer",
        reward_mode="log_return",
        reward_shaping_config={
            "enabled": True,
            "pack_id": "trend_entry_horizon_split_candidate_v1",
            "multi_horizon_return_weights": {"h20": 1.0},
            "new_entry_horizon_weights": {"h5": 1.0},
            "retrace_penalty_coef": 0.0,
        },
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs1, _reward1, _terminated1, _truncated1, info1 = env.step(
        np.asarray([1], dtype=int)
    )
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(
        np.asarray([1], dtype=int)
    )

    first_symbol = _as_dict(
        _as_list(_as_dict(info1.get("reward_candidate_shaping") or {}).get("per_symbol") or [])[0]
    )
    second_symbol = _as_dict(
        _as_list(_as_dict(info2.get("reward_candidate_shaping") or {}).get("per_symbol") or [])[0]
    )
    assert first_symbol["symbol"] == "000001.SZ"
    assert first_symbol["horizon_profile"] == "new_entry"
    assert first_symbol["horizon_weights"] == {
        "h5": 1.0,
        "h10": 0.0,
        "h20": 0.0,
        "h60": 0.0,
    }
    assert second_symbol["horizon_profile"] == "default"
    assert second_symbol["horizon_weights"] == {
        "h5": 0.0,
        "h10": 0.0,
        "h20": 1.0,
        "h60": 0.0,
    }


def test_seat_portfolio_env_reward_candidate_shaping_supports_h60_and_false_reversal_penalty() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0] * 25 + [13.0] * 20 + [11.5] * 75, dtype=float))
    env = build_single_symbol_env(
        df,
        trader_id="explorer_rl_trainer",
        reward_mode="log_return",
        reward_shaping_config={
            "enabled": True,
            "pack_id": "explorer_reward_regression_v1",
            "multi_horizon_return_weights": {"h5": 0.0, "h10": 0.0, "h20": 0.0, "h60": 1.0},
            "retrace_penalty_coef": 0.0,
            "extension_gate": {
                "min_unrealized_pnl_ratio": 0.0,
                "min_take_profit_progress_ratio": 2.0,
                "max_retrace_from_peak_ratio": 0.0,
                "bonus": 0.0,
            },
            "false_repair_penalty": {
                "min_peak_pnl_ratio": 0.05,
                "decay_confirm_window": "short",
                "penalty": 0.02,
            },
        },
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs1, _reward1, _terminated1, _truncated1, _info1 = env.step(np.asarray([1], dtype=int))
    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([1], dtype=int))

    shaping = _as_dict(info2.get("reward_candidate_shaping") or {})
    components = _as_dict(shaping.get("components") or {})
    per_symbol = _as_list(shaping.get("per_symbol") or [])
    assert bool(shaping.get("enabled")) is True
    assert str(shaping.get("pack_id") or "") == "explorer_reward_regression_v1"
    assert _as_float(components.get("multi_horizon_return") or 0.0) > 0.0
    assert _as_float(components.get("false_reversal_penalty") or 0.0) > 0.0
    assert len(per_symbol) == 1
    symbol_summary = _as_dict(per_symbol[0])
    assert _as_float(symbol_summary.get("ret60") or 0.0) > 0.0
    assert _as_float(symbol_summary.get("false_reversal_penalty") or 0.0) > 0.0
    assert _as_float(info2.get("reward_candidate_reward_adjustment") or 0.0) > 0.0
    assert float(reward2) != 0.0


def test_reward_candidate_nonrisk_reduce_continuity_penalty_preserves_default_and_exempts_stop_loss() -> None:
    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del symbol, current_step, horizon_days
        return None

    common = {"enabled": True, "multi_horizon_return_weights": {}}
    plans = [
        {
            "current_position_ratio": 0.60,
            "target_position_ratio": 0.20,
            "signal": "hold",
        }
    ]
    default_out = build_reward_candidate_shaping(
        reward_shaping_config=common,
        current_step=1,
        symbol_views=[],
        slot_action_plans=plans,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    default_summary = _as_dict(default_out.get("nonrisk_reduce_continuity") or {})
    assert bool(default_summary.get("enabled")) is False
    assert _as_float(default_out.get("reward_adjustment") or 0.0) == 0.0

    candidate_config = {
        **common,
        "nonrisk_reduce_continuity_penalty": {"coef": 0.004, "free_delta": 0.15},
    }
    candidate_out = build_reward_candidate_shaping(
        reward_shaping_config=candidate_config,
        current_step=1,
        symbol_views=[],
        slot_action_plans=plans,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    candidate_components = _as_dict(candidate_out.get("components") or {})
    candidate_summary = _as_dict(candidate_out.get("nonrisk_reduce_continuity") or {})
    assert _as_int(candidate_summary.get("qualifying_position_count") or 0) == 1
    assert _as_float(candidate_components.get("nonrisk_reduce_continuity_penalty") or 0.0) == pytest.approx(
        0.001
    )
    assert _as_float(candidate_out.get("reward_adjustment") or 0.0) == pytest.approx(-0.001)

    stop_loss_out = build_reward_candidate_shaping(
        reward_shaping_config=candidate_config,
        current_step=1,
        symbol_views=[],
        slot_action_plans=[{**plans[0], "signal": "stop_loss"}],
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    stop_loss_summary = _as_dict(stop_loss_out.get("nonrisk_reduce_continuity") or {})
    assert _as_int(stop_loss_summary.get("qualifying_position_count") or 0) == 0
    assert _as_float(stop_loss_out.get("reward_adjustment") or 0.0) == 0.0

    small_reduce_out = build_reward_candidate_shaping(
        reward_shaping_config=candidate_config,
        current_step=1,
        symbol_views=[],
        slot_action_plans=[
            {
                "current_position_ratio": 0.60,
                "target_position_ratio": 0.50,
                "signal": "hold",
            }
        ],
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    small_reduce_summary = _as_dict(small_reduce_out.get("nonrisk_reduce_continuity") or {})
    assert _as_int(small_reduce_summary.get("qualifying_position_count") or 0) == 0
    assert _as_float(small_reduce_out.get("reward_adjustment") or 0.0) == 0.0


def test_reward_candidate_position_weighted_multi_horizon_return_preserves_default_and_scales_by_value() -> None:
    future_h5 = {"A": 110.0, "B": 90.0}

    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del current_step
        return future_h5.get(symbol) if horizon_days == 5 else None

    views = [
        {"symbol": "A", "shares": 1.0, "current_price": 100.0},
        {"symbol": "B", "shares": 9.0, "current_price": 100.0},
    ]
    common = {
        "enabled": True,
        "multi_horizon_return_weights": {"h5": 1.0},
        "retrace_penalty_coef": 0.0,
    }
    default_out = build_reward_candidate_shaping(
        reward_shaping_config=common,
        current_step=1,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    explicit_equal_out = build_reward_candidate_shaping(
        reward_shaping_config={**common, "multi_horizon_return_aggregation": "equal_active_v1"},
        current_step=1,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    position_weighted_out = build_reward_candidate_shaping(
        reward_shaping_config={**common, "multi_horizon_return_aggregation": "position_weighted_v1"},
        current_step=1,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(default_out["reward_adjustment"]) == pytest.approx(0.0)
    assert default_out == explicit_equal_out
    assert _as_float(position_weighted_out["reward_adjustment"]) == pytest.approx(-0.08)


def test_reward_candidate_strict_horizon_maturity_renormalizes_only_available_labels() -> None:
    future_prices = {
        ("A", 5): 110.0,
        ("A", 10): 120.0,
    }

    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del current_step
        return future_prices.get((symbol, horizon_days))

    out = build_reward_candidate_shaping(
        reward_shaping_config={
            "enabled": True,
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.20,
                "h20": 0.45,
                "h60": 0.30,
            },
            "retrace_penalty_coef": 0.0,
        },
        current_step=1,
        symbol_views=[{"symbol": "A", "shares": 1.0, "current_price": 100.0}],
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(out["reward_adjustment"]) == pytest.approx(0.18)
    symbol_summary = _as_dict(_as_list(out.get("per_symbol") or [])[0])
    assert symbol_summary["missing_horizons"] == ["h20", "h60"]
    assert symbol_summary["effective_horizon_weights"] == {
        "h5": pytest.approx(0.2),
        "h10": pytest.approx(0.8),
        "h20": 0.0,
        "h60": 0.0,
    }


def test_reward_candidate_strict_horizon_maturity_returns_zero_when_no_label_is_mature() -> None:
    def _lookup_future_price_fn(
        *,
        symbol: str,
        current_step: int,
        horizon_days: int,
    ) -> float | None:
        del symbol, current_step, horizon_days
        return None

    out = build_reward_candidate_shaping(
        reward_shaping_config={
            "enabled": True,
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_weights": {
                "h5": 0.05,
                "h10": 0.35,
                "h20": 0.50,
                "h60": 0.10,
            },
            "retrace_penalty_coef": 0.0,
        },
        current_step=1,
        symbol_views=[{"symbol": "A", "shares": 1.0, "current_price": 100.0}],
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(out["reward_adjustment"]) == pytest.approx(0.0)
    symbol_summary = _as_dict(_as_list(out.get("per_symbol") or [])[0])
    assert symbol_summary["missing_horizons"] == ["h5", "h10", "h20", "h60"]
    assert symbol_summary["effective_horizon_weights"] == {
        "h5": 0.0,
        "h10": 0.0,
        "h20": 0.0,
        "h60": 0.0,
    }


def test_seat_portfolio_env_strict_horizon_maturity_does_not_clamp_to_terminal_price(
) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0] * 29 + [20.0], dtype=float))
    env = build_single_symbol_env(
        df,
        trader_id="trend_rl_trainer",
        reward_mode="log_return",
        reward_shaping_config={
            "enabled": True,
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            "multi_horizon_return_weights": {"h5": 0.5, "h10": 0.5},
            "retrace_penalty_coef": 0.0,
        },
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    assert env._lookup_future_price(  # noqa: SLF001
        symbol="000001.SZ",
        current_step=5,
        horizon_days=5,
    ) is None


def test_reward_candidate_uses_short_horizon_only_for_aligned_new_entries() -> None:
    future_prices = {
        ("A", 5): 110.0,
        ("A", 20): 140.0,
        ("B", 5): 90.0,
        ("B", 20): 120.0,
    }

    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del current_step
        return future_prices.get((symbol, horizon_days))

    config = {
        "enabled": True,
        "multi_horizon_return_weights": {"h20": 1.0},
        "new_entry_horizon_weights": {"h5": 1.0},
        "retrace_penalty_coef": 0.0,
    }
    views = [
        {"symbol": "A", "shares": 1.0, "current_price": 100.0},
        {"symbol": "B", "shares": 1.0, "current_price": 100.0},
    ]
    plans = [
        {
            "symbol": "A",
            "current_position_ratio": 0.0,
            "target_position_ratio": 0.2,
        },
        {
            "symbol": "B",
            "current_position_ratio": 0.2,
            "target_position_ratio": 0.2,
        },
    ]

    out = build_reward_candidate_shaping(
        reward_shaping_config=config,
        current_step=1,
        symbol_views=views,
        slot_action_plans=plans,
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(out["reward_adjustment"]) == pytest.approx(0.15)
    per_symbol = {
        str(item.get("symbol")): _as_dict(item)
        for item in _as_list(out.get("per_symbol") or [])
        if isinstance(item, dict)
    }
    assert per_symbol["A"]["horizon_profile"] == "new_entry"
    assert per_symbol["A"]["horizon_weights"] == {
        "h5": 1.0,
        "h10": 0.0,
        "h20": 0.0,
        "h60": 0.0,
    }
    assert per_symbol["B"]["horizon_profile"] == "default"
    assert per_symbol["B"]["horizon_weights"] == {
        "h5": 0.0,
        "h10": 0.0,
        "h20": 1.0,
        "h60": 0.0,
    }


def test_reward_candidate_new_entry_horizon_falls_back_when_symbol_cannot_align() -> None:
    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del symbol, current_step
        return 110.0 if horizon_days == 5 else 120.0 if horizon_days == 20 else None

    common = {
        "enabled": True,
        "multi_horizon_return_weights": {"h20": 1.0},
        "retrace_penalty_coef": 0.0,
    }
    views = [{"symbol": "A", "shares": 1.0, "current_price": 100.0}]
    baseline = build_reward_candidate_shaping(
        reward_shaping_config=common,
        current_step=1,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    unaligned = build_reward_candidate_shaping(
        reward_shaping_config={**common, "new_entry_horizon_weights": {"h5": 1.0}},
        current_step=1,
        symbol_views=views,
        slot_action_plans=[
            {
                "current_position_ratio": 0.0,
                "target_position_ratio": 0.2,
            }
        ],
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(unaligned["reward_adjustment"]) == pytest.approx(
        _as_float(baseline["reward_adjustment"])
    )
    symbol_summary = _as_dict(_as_list(unaligned.get("per_symbol") or [])[0])
    assert symbol_summary["horizon_profile"] == "default"


def test_reward_candidate_position_weighted_multi_horizon_return_handles_equal_values_cash_and_bad_mode() -> None:
    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del current_step
        if horizon_days != 5:
            return None
        return {"A": 110.0, "B": 45.0}.get(symbol)

    common = {
        "enabled": True,
        "multi_horizon_return_weights": {"h5": 1.0},
        "retrace_penalty_coef": 0.0,
    }
    equal_value_views = [
        {"symbol": "A", "shares": 1.0, "current_price": 100.0},
        {"symbol": "B", "shares": 2.0, "current_price": 50.0},
    ]
    equal_out = build_reward_candidate_shaping(
        reward_shaping_config={**common, "multi_horizon_return_aggregation": "equal_active_v1"},
        current_step=1,
        symbol_views=equal_value_views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    weighted_out = build_reward_candidate_shaping(
        reward_shaping_config={**common, "multi_horizon_return_aggregation": "position_weighted_v1"},
        current_step=1,
        symbol_views=equal_value_views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    cash_out = build_reward_candidate_shaping(
        reward_shaping_config={**common, "multi_horizon_return_aggregation": "position_weighted_v1"},
        current_step=1,
        symbol_views=[{"symbol": "A", "shares": 0.0, "current_price": 100.0}],
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert weighted_out == equal_out
    assert _as_float(cash_out["reward_adjustment"]) == 0.0
    with pytest.raises(ValueError, match="unsupported_multi_horizon_return_aggregation"):
        build_reward_candidate_shaping(
            reward_shaping_config={**common, "multi_horizon_return_aggregation": "unknown"},
            current_step=1,
            symbol_views=equal_value_views,
            lookup_future_price_fn=_lookup_future_price_fn,
        )


def test_reward_candidate_portfolio_exposure_weighted_return_scales_by_account_exposure() -> None:
    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del current_step
        if horizon_days != 5:
            return None
        return {"A": 110.0, "B": 90.0}.get(symbol)

    common = {
        "enabled": True,
        "multi_horizon_return_weights": {"h5": 1.0},
        "retrace_penalty_coef": 0.0,
    }
    views = [
        {
            "symbol": "A",
            "shares": 1.0,
            "current_price": 100.0,
            "total_portfolio_value": 10000.0,
        },
        {
            "symbol": "B",
            "shares": 9.0,
            "current_price": 100.0,
            "total_portfolio_value": 10000.0,
        },
    ]

    out = build_reward_candidate_shaping(
        reward_shaping_config={
            **common,
            "multi_horizon_return_aggregation": "portfolio_exposure_weighted_v1",
        },
        current_step=1,
        symbol_views=views,
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(out["reward_adjustment"]) == pytest.approx(-0.008)


def test_reward_candidate_portfolio_exposure_weighted_return_rejects_missing_account_value() -> None:
    with pytest.raises(
        ValueError,
        match="portfolio_exposure_weighted_v1_requires_positive_total_portfolio_value",
    ):
        build_reward_candidate_shaping(
            reward_shaping_config={
                "enabled": True,
                "multi_horizon_return_weights": {"h5": 1.0},
                "multi_horizon_return_aggregation": "portfolio_exposure_weighted_v1",
            },
            current_step=1,
            symbol_views=[{"symbol": "A", "shares": 1.0, "current_price": 100.0}],
            lookup_future_price_fn=lambda **_kwargs: 110.0,
        )


def test_reward_candidate_portfolio_exposure_weighted_return_all_cash_is_zero() -> None:
    out = build_reward_candidate_shaping(
        reward_shaping_config={
            "enabled": True,
            "multi_horizon_return_weights": {"h5": 1.0},
            "multi_horizon_return_aggregation": "portfolio_exposure_weighted_v1",
        },
        current_step=1,
        symbol_views=[
            {
                "symbol": "A",
                "shares": 0.0,
                "current_price": 100.0,
                "total_portfolio_value": 10_000.0,
            }
        ],
        lookup_future_price_fn=lambda **_kwargs: 110.0,
    )

    assert _as_float(out["reward_adjustment"]) == 0.0
    assert _as_int(out["active_symbol_count"]) == 0


def test_reward_candidate_cross_sectional_excess_rewards_relative_winner() -> None:
    def _lookup_future_price_fn(*, symbol: str, current_step: int, horizon_days: int) -> float | None:
        del current_step
        if horizon_days != 5:
            return None
        return {"A": 110.0, "B": 90.0}.get(symbol)

    common = {
        "enabled": True,
        "multi_horizon_return_weights": {"h5": 1.0},
        "multi_horizon_return_aggregation": "portfolio_exposure_weighted_cross_sectional_v1",
        "future_horizon_maturity_mode": "strict_available_renormalized_v1",
        "retrace_penalty_coef": 0.0,
    }
    slot_plans = [
        {"symbol": "A", "current_price": 100.0},
        {"symbol": "B", "current_price": 100.0},
    ]
    winner = build_reward_candidate_shaping(
        reward_shaping_config=common,
        current_step=1,
        symbol_views=[
            {
                "symbol": "A",
                "shares": 10.0,
                "current_price": 100.0,
                "total_portfolio_value": 10_000.0,
            }
        ],
        slot_action_plans=slot_plans,
        lookup_future_price_fn=_lookup_future_price_fn,
    )
    loser = build_reward_candidate_shaping(
        reward_shaping_config=common,
        current_step=1,
        symbol_views=[
            {
                "symbol": "B",
                "shares": 10.0,
                "current_price": 100.0,
                "total_portfolio_value": 10_000.0,
            }
        ],
        slot_action_plans=slot_plans,
        lookup_future_price_fn=_lookup_future_price_fn,
    )

    assert _as_float(winner["cross_sectional_reference_return"]) == pytest.approx(0.0)
    assert _as_float(winner["reward_adjustment"]) == pytest.approx(0.01)
    assert _as_float(loser["reward_adjustment"]) == pytest.approx(-0.01)


def test_reward_candidate_cross_sectional_excess_all_cash_is_zero() -> None:
    out = build_reward_candidate_shaping(
        reward_shaping_config={
            "enabled": True,
            "multi_horizon_return_weights": {"h5": 1.0},
            "multi_horizon_return_aggregation": (
                "portfolio_exposure_weighted_cross_sectional_v1"
            ),
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
        },
        current_step=1,
        symbol_views=[],
        slot_action_plans=[{"symbol": "A", "current_price": 100.0}],
        lookup_future_price_fn=lambda **_kwargs: 110.0,
    )

    assert _as_float(out["reward_adjustment"]) == 0.0
    assert _as_int(out["active_symbol_count"]) == 0
    assert _as_int(out["cross_sectional_reference_count"]) == 1


def test_reward_candidate_cross_sectional_excess_immature_tail_is_zero() -> None:
    out = build_reward_candidate_shaping(
        reward_shaping_config={
            "enabled": True,
            "multi_horizon_return_weights": {"h5": 1.0},
            "multi_horizon_return_aggregation": (
                "portfolio_exposure_weighted_cross_sectional_v1"
            ),
            "future_horizon_maturity_mode": "strict_available_renormalized_v1",
        },
        current_step=1,
        symbol_views=[
            {
                "symbol": "A",
                "shares": 10.0,
                "current_price": 100.0,
                "total_portfolio_value": 10_000.0,
            }
        ],
        slot_action_plans=[{"symbol": "A", "current_price": 100.0}],
        lookup_future_price_fn=lambda **_kwargs: None,
    )

    assert _as_float(out["reward_adjustment"]) == 0.0
    assert _as_int(out["active_symbol_count"]) == 1
    assert _as_int(out["cross_sectional_reference_count"]) == 0


def test_reward_candidate_cross_sectional_excess_rejects_missing_slot_prices() -> None:
    with pytest.raises(
        ValueError,
        match="portfolio_exposure_weighted_cross_sectional_v1_requires_active_slot_prices",
    ):
        build_reward_candidate_shaping(
            reward_shaping_config={
                "enabled": True,
                "multi_horizon_return_weights": {"h5": 1.0},
                "multi_horizon_return_aggregation": (
                    "portfolio_exposure_weighted_cross_sectional_v1"
                ),
                "future_horizon_maturity_mode": "strict_available_renormalized_v1",
            },
            current_step=1,
            symbol_views=[],
            slot_action_plans=[{"symbol": "A"}],
            lookup_future_price_fn=lambda **_kwargs: 110.0,
        )


def test_seat_portfolio_env_uses_precomputed_market_matrix_and_preserves_fallback_cache(monkeypatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(80, 10.0))
    call_counter = {"count": 0}
    original_build_symbol_market_observation_view = rl_runtime.build_symbol_market_observation_view

    def _wrapped_build_symbol_market_observation_view(*args, **kwargs):
        call_counter["count"] += 1
        return original_build_symbol_market_observation_view(*args, **kwargs)

    monkeypatch.setattr(
        rl_runtime,
        "build_symbol_market_observation_view",
        _wrapped_build_symbol_market_observation_view,
    )

    env = build_single_symbol_env(df)

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._clear_runtime_observation_caches()
    call_counter["count"] = 0

    env._build_state()
    env._build_state()
    assert call_counter["count"] == 0

    env._current_step = 1
    env._build_state()
    assert call_counter["count"] == 0

    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    symbol_env._seat_cached_market_state_matrix = None
    env._clear_runtime_observation_caches()

    env._build_state()
    env._build_state()
    assert call_counter["count"] == 1


def test_seat_portfolio_env_precomputed_market_matrix_preserves_step_trajectory() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 12.0, 80))
    fast_env = build_single_symbol_env(df)
    fallback_env = build_single_symbol_env(df)
    reset_options: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    fast_env.reset(seed=7, options=reset_options)
    fallback_env.reset(seed=7, options=reset_options)
    fallback_symbol_env = fallback_env._get_or_create_symbol_env("000001.SZ")
    fallback_symbol_env._seat_cached_market_state_matrix = None
    fast_env._clear_runtime_observation_caches()
    fallback_env._clear_runtime_observation_caches()

    np.testing.assert_allclose(fast_env._build_state(), fallback_env._build_state(), rtol=0.0, atol=0.0)
    action = np.asarray([1], dtype=int)
    for _ in range(4):
        fast_obs, fast_reward, fast_terminated, fast_truncated, fast_info = fast_env.step(action)
        fallback_obs, fallback_reward, fallback_terminated, fallback_truncated, fallback_info = fallback_env.step(action)

        np.testing.assert_allclose(fast_obs, fallback_obs, rtol=0.0, atol=0.0)
        assert fast_reward == fallback_reward
        assert fast_terminated == fallback_terminated
        assert fast_truncated == fallback_truncated
        assert fast_info["trades"] == fallback_info["trades"]
        assert fast_env._balance == fallback_env._balance
        assert fast_env._positions == fallback_env._positions
        assert fast_env._avg_costs == fallback_env._avg_costs


def test_seat_portfolio_env_reset_reuses_static_market_caches_without_changing_trajectory() -> None:
    import numpy as np

    frames = {
        f"{index:06d}.SZ": build_env_market_frame(
            close=np.linspace(10.0 + index, 12.0 + index, 80),
            symbol=f"{index:06d}.SZ",
        )
        for index in range(1, 3)
    }
    cached_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=7,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        emit_step_info=False,
    )
    baseline_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=7,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        emit_step_info=False,
    )
    options: dict[str, object] = {"fixed_active_symbols": list(frames)}
    action = np.asarray([1, 1], dtype=int)

    for _episode in range(2):
        cached_obs, _cached_reset_info = cached_env.reset(seed=7, options=options)
        baseline_obs, _baseline_reset_info = baseline_env.reset(seed=7, options=options)
        # This full clear recreates the pre-optimization reset behavior.
        baseline_env._clear_runtime_observation_caches()
        baseline_obs = baseline_env._build_state()
        np.testing.assert_allclose(cached_obs, baseline_obs, rtol=0.0, atol=0.0)

        for _step in range(4):
            cached_result = cached_env.step(action)
            baseline_result = baseline_env.step(action)
            np.testing.assert_allclose(cached_result[0], baseline_result[0], rtol=0.0, atol=0.0)
            assert cached_result[1:] == baseline_result[1:]

    assert cached_env._market_state_cache
    assert cached_env._step_price_cache
    assert cached_env._step_date_cache
    assert cached_env._tradability_result_cache


def test_seat_portfolio_env_does_not_zero_fill_market_observation_failure(monkeypatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(80, 10.0))

    def _raise_market_observation_error(*_args, **_kwargs):
        raise RuntimeError("market_observation_fixture_error")

    env = build_single_symbol_env(df)
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    symbol_env._seat_cached_market_state_matrix = None
    env._clear_runtime_observation_caches()

    monkeypatch.setattr(rl_runtime, "build_symbol_market_observation_view", _raise_market_observation_error)

    with pytest.raises(RuntimeError, match="rl_market_observation_build_failed"):
        env._build_state()


def test_seat_portfolio_env_price_date_fast_view_preserves_offsets_and_cache() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import build_symbol_price_date_fast_view

    dates = pd.date_range("2025-01-01", periods=12, freq="D")
    close = np.asarray([10.0 + i for i in range(len(dates))], dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    fast_view = build_symbol_price_date_fast_view(data=df)
    close_values = fast_view["close_values"]
    date_values = fast_view["date_values"]
    assert close_values is not None
    assert date_values is not None
    np.testing.assert_allclose(np.asarray(close_values, dtype=np.float32), close.astype(np.float32))
    assert _require_timestamp(date_values[4]) == pd.Timestamp(dates[4])

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=3,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    observed_price = env._get_step_price(env=symbol_env, current_step=2, for_trade=False)
    trade_price = env._get_step_price(env=symbol_env, current_step=2, for_trade=True)
    observed_date = env._get_step_date(env=symbol_env, current_step=2, for_trade=False)
    trade_date = env._get_step_date(env=symbol_env, current_step=2, for_trade=True)

    assert observed_price == float(close[4])
    assert trade_price == float(close[5])
    assert _require_timestamp(observed_date) == pd.Timestamp(dates[4])
    assert _require_timestamp(trade_date) == pd.Timestamp(dates[5])

    cached_close_values = symbol_env._seat_cached_close_values
    cached_date_values = symbol_env._seat_cached_date_values
    assert isinstance(cached_close_values, np.ndarray)
    assert isinstance(cached_date_values, list)
    cached_close_values[4] = 999.0
    cached_date_values[4] = pd.Timestamp("2099-01-01")
    assert env._get_step_price(env=symbol_env, current_step=2, for_trade=False) == float(close[4])
    assert _require_timestamp(env._get_step_date(env=symbol_env, current_step=2, for_trade=False)) == pd.Timestamp(dates[4])


def test_seat_portfolio_env_steps_observation_t_to_trade_and_state_t_plus_1() -> None:
    close = np.asarray([10.0 + index * 0.1 for index in range(30)], dtype=float)
    df = build_env_market_frame(close=close)
    env = build_single_symbol_env(df)
    _initial_obs, _reset_info = env.reset(
        seed=1,
        options={"fixed_active_symbols": ["000001.SZ"]},
    )
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    dates = list(pd.to_datetime(df["date"]))

    assert env._current_step == 0
    assert _require_timestamp(
        env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=False)
    ) == pd.Timestamp(dates[19])

    expected_trade_dates: list[pd.Timestamp] = []
    terminated = False
    first_step_info: dict[str, object] = {}
    first_purchase_date: pd.Timestamp | None = None
    while not terminated:
        expected_trade_dates.append(
            _require_timestamp(
                env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=True)
            )
        )
        _obs, _reward, terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
        if len(expected_trade_dates) == 1:
            first_step_info = dict(info)
            purchase_lots = env._purchase_dates.get("000001.SZ") or []
            assert purchase_lots
            first_purchase_date = pd.Timestamp(purchase_lots[0][0])
            assert env._current_step == 1
            assert _require_timestamp(
                env._get_step_date(env=symbol_env, current_step=env._current_step, for_trade=False)
            ) == pd.Timestamp(dates[20])

    assert expected_trade_dates == [pd.Timestamp(value) for value in dates[20:30]]
    assert len(set(expected_trade_dates)) == 10
    buy_trades = [
        row
        for row in _as_list(first_step_info.get("trades") or [])
        if isinstance(row, dict) and row.get("action") == "buy" and bool(row.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert _as_float(buy_trades[0].get("price")) == pytest.approx(float(close[20]))
    assert first_purchase_date == pd.Timestamp(dates[20])


def test_tradability_market_snapshot_reuses_frame_without_stale_values() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0 + index for index in range(80)], dtype=float))
    env = build_single_symbol_env(df)
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    cache: dict[str, pd.DataFrame] = {}

    def build(*, current_step: int, market_snapshot_cache: dict[str, pd.DataFrame] | None) -> pd.DataFrame:
        return build_tradability_market_snapshot(
            symbol="000001.SZ",
            current_step=current_step,
            for_trade=True,
            window_size=20,
            get_or_create_symbol_env_fn=env._get_or_create_symbol_env,
            get_step_date_fn=env._get_step_date,
            diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
            market_snapshot_cache=market_snapshot_cache,
        )

    uncached_first = build(current_step=0, market_snapshot_cache=None)
    cached_first = build(current_step=0, market_snapshot_cache=cache)
    pd.testing.assert_frame_equal(uncached_first, cached_first)

    uncached_second = build(current_step=1, market_snapshot_cache=None)
    cached_second = build(current_step=1, market_snapshot_cache=cache)
    assert cached_first is cached_second
    pd.testing.assert_frame_equal(uncached_second, cached_second)
    assert float(cached_second.loc["000001.SZ", "close"]) == float(symbol_env._seat_cached_close_values[21])


def test_tradability_market_facts_match_legacy_snapshot() -> None:
    import numpy as np

    df = build_env_market_frame(close=np.asarray([10.0 + index for index in range(80)], dtype=float))
    env = build_single_symbol_env(df)
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    facts = build_tradability_market_facts(
        symbol="000001.SZ",
        current_step=1,
        for_trade=True,
        window_size=20,
        get_or_create_symbol_env_fn=env._get_or_create_symbol_env,
        get_step_date_fn=env._get_step_date,
        diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
    )
    snapshot = build_tradability_market_snapshot(
        symbol="000001.SZ",
        current_step=1,
        for_trade=True,
        window_size=20,
        get_or_create_symbol_env_fn=env._get_or_create_symbol_env,
        get_step_date_fn=env._get_step_date,
        diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
    )

    assert str(facts["symbol"]) == "000001.SZ"
    assert str(facts["bar_date"]) == str(snapshot.loc["000001.SZ", "bar_date"])
    for column in ("open", "high", "low", "close", "volume"):
        assert float(facts[column]) == float(snapshot.loc["000001.SZ", column])


def test_seat_portfolio_env_tradability_facts_keep_dataframe_step_semantics(monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.linspace(10.0, 12.0, 80))
    facts_env = build_single_symbol_env(df, emit_step_info=True)
    dataframe_env = build_single_symbol_env(df, emit_step_info=True)

    def _legacy_dataframe_facts(*, symbol: str, current_step: int, for_trade: bool) -> pd.DataFrame:
        return build_tradability_market_snapshot(
            symbol=symbol,
            current_step=current_step,
            for_trade=for_trade,
            window_size=20,
            get_or_create_symbol_env_fn=dataframe_env._get_or_create_symbol_env,
            get_step_date_fn=dataframe_env._get_step_date,
            diagnostic_exceptions=(RuntimeError, TypeError, ValueError, KeyError, AttributeError, IndexError),
        )

    monkeypatch.setattr(dataframe_env, "_build_tradability_market_facts", _legacy_dataframe_facts)
    options: dict[str, object] = {"fixed_active_symbols": ["000001.SZ"]}
    facts_obs, _ = facts_env.reset(seed=17, options=options)
    dataframe_obs, _ = dataframe_env.reset(seed=17, options=options)
    np.testing.assert_allclose(facts_obs, dataframe_obs, rtol=0.0, atol=0.0)

    for action in (np.asarray([4], dtype=int), np.asarray([0], dtype=int), np.asarray([2], dtype=int)) * 12:
        facts_obs, facts_reward, facts_done, facts_truncated, facts_info = facts_env.step(action)
        dataframe_obs, dataframe_reward, dataframe_done, dataframe_truncated, dataframe_info = dataframe_env.step(action)
        np.testing.assert_allclose(facts_obs, dataframe_obs, rtol=0.0, atol=0.0)
        assert float(facts_reward) == float(dataframe_reward)
        assert bool(facts_done) is bool(dataframe_done)
        assert bool(facts_truncated) is bool(dataframe_truncated)
        assert facts_info == dataframe_info
        if facts_done or facts_truncated:
            break


def test_seat_portfolio_env_symbol_block_keeps_legacy_market_state_boundary() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import build_symbol_market_observation_view

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.linspace(10.0, 12.0, len(dates))
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.linspace(-0.1, 0.1, len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close + 1.0,
            "middleband": close,
            "lowerband": close - 1.0,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
            "sector_pct_change": np.linspace(-0.02, 0.02, len(dates)),
            "sector_turnover_rate": np.full(len(dates), 1.2),
            "sector_count": np.full(len(dates), 3.0),
            "industry_net_amount": np.full(len(dates), 1.0e8),
            "concept_net_amount": np.full(len(dates), 8.0e7),
            "industry_flow_balance_ratio": np.full(len(dates), 0.1),
            "concept_flow_balance_ratio": np.full(len(dates), 0.08),
            "industry_net_amount_per_company": np.full(len(dates), 2.0e6),
            "sector_heat_strength": np.full(len(dates), 0.5),
            "sector_heat_persistence": np.full(len(dates), 0.4),
            "sector_breadth_ratio": np.full(len(dates), 0.6),
            "sector_concentration_hhi": np.full(len(dates), 0.2),
            "cyq_winner_rate": np.full(len(dates), 0.55),
            "cyq_cost_50pct": np.full(len(dates), 10.5),
            "cyq_cost_band_width": np.full(len(dates), 1.1),
            "cyq_price_to_cost50": np.full(len(dates), 0.03),
            "market_env_prob_high_volatility": np.full(len(dates), 0.05),
            "market_env_prob_low_volatility": np.full(len(dates), 0.15),
            "market_env_prob_trend_up": np.full(len(dates), 0.55),
            "market_env_prob_trend_down": np.full(len(dates), 0.05),
            "market_env_prob_neutral": np.full(len(dates), 0.20),
            "market_env_probability_top1": np.full(len(dates), 0.55),
            "market_env_probability_top2_margin": np.full(len(dates), 0.35),
            "market_env_probability_entropy": np.full(len(dates), 0.72),
            "market_env_probability_missing_flag": np.zeros(len(dates)),
            "market_env_trend_axis_score_candidate": np.full(len(dates), 1.0),
            "market_env_volatility_axis_score_candidate": np.full(len(dates), -1.0),
            "market_env_location_axis_score_candidate": np.full(len(dates), 0.2),
            "market_env_transition_axis_score_candidate": np.zeros(len(dates)),
            "market_env_confidence_stability_axis_score_candidate": np.full(len(dates), 0.8),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.6, "buy_step_ratio": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    helper_view = build_symbol_market_observation_view(
        data=df,
        current_step=0,
        window_size=20,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        state_standardization_mode="window",
    )
    block = env._build_symbol_block(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        cash=float(env._initial_balance),
        total_portfolio_value=float(env._initial_balance),
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)

    np.testing.assert_allclose(
        block[: len(helper_market_state)],
        helper_market_state,
        rtol=1e-6,
        atol=1e-6,
    )
    runtime_meta = rl_runtime._extract_runtime_risk_meta_from_env(symbol_env)
    assert runtime_meta["max_position_size"] == 0.6
    assert runtime_meta["buy_step_ratio"] == 0.2


def test_symbol_market_observation_view_matches_legacy_probe_and_missing_columns() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import (
        D1_MARKET_ENV_PROBE_FEATURE_NAMES,
        D1_STOCK_BEHAVIOR_FEATURE_NAMES,
        build_symbol_market_observation_view,
    )

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.linspace(10.0, 11.0, len(dates))
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close + 0.1,
            "low": close - 0.1,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.linspace(-0.05, 0.05, len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close + 1.0,
            "middleband": close,
            "lowerband": close - 1.0,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    if D1_MARKET_ENV_PROBE_FEATURE_NAMES:
        df[D1_MARKET_ENV_PROBE_FEATURE_NAMES[0]] = np.linspace(0.0, 1.0, len(dates))
    if D1_STOCK_BEHAVIOR_FEATURE_NAMES:
        df[D1_STOCK_BEHAVIOR_FEATURE_NAMES[0]] = np.linspace(-1.0, 1.0, len(dates))

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_market_env_probe_features=True,
        enable_stock_behavior_features=True,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    helper_view = build_symbol_market_observation_view(
        data=df,
        current_step=3,
        window_size=20,
        enable_market_env_probe_features=True,
        enable_stock_behavior_features=True,
        state_standardization_mode="window",
    )
    block = env._build_symbol_block(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=3,
        cash=float(env._initial_balance),
        total_portfolio_value=float(env._initial_balance),
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)

    np.testing.assert_allclose(
        block[: len(helper_market_state)],
        helper_market_state,
        rtol=1e-6,
        atol=1e-6,
    )
    assert len(helper_view["feature_names"]) == len(helper_market_state)


def test_seat_portfolio_build_state_uses_seat_native_market_state_full_vector() -> None:
    import numpy as np

    from strategies.ai_traders.trader_stable_observation import build_symbol_market_observation_view

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.linspace(10.0, 12.0, len(dates))
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.linspace(-0.1, 0.1, len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close + 1.0,
            "middleband": close,
            "lowerband": close - 1.0,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
            "sector_pct_change": np.linspace(-0.02, 0.02, len(dates)),
            "sector_turnover_rate": np.full(len(dates), 1.2),
            "sector_count": np.full(len(dates), 3.0),
            "industry_net_amount": np.full(len(dates), 1.0e8),
            "concept_net_amount": np.full(len(dates), 8.0e7),
            "industry_flow_balance_ratio": np.full(len(dates), 0.1),
            "concept_flow_balance_ratio": np.full(len(dates), 0.08),
            "industry_net_amount_per_company": np.full(len(dates), 2.0e6),
            "sector_heat_strength": np.full(len(dates), 0.5),
            "sector_heat_persistence": np.full(len(dates), 0.4),
            "sector_breadth_ratio": np.full(len(dates), 0.6),
            "sector_concentration_hhi": np.full(len(dates), 0.2),
            "cyq_winner_rate": np.full(len(dates), 0.55),
            "cyq_cost_50pct": np.full(len(dates), 10.5),
            "cyq_cost_band_width": np.full(len(dates), 1.1),
            "cyq_price_to_cost50": np.full(len(dates), 0.03),
            "market_env_prob_high_volatility": np.full(len(dates), 0.05),
            "market_env_prob_low_volatility": np.full(len(dates), 0.15),
            "market_env_prob_trend_up": np.full(len(dates), 0.55),
            "market_env_prob_trend_down": np.full(len(dates), 0.05),
            "market_env_prob_neutral": np.full(len(dates), 0.20),
            "market_env_probability_top1": np.full(len(dates), 0.55),
            "market_env_probability_top2_margin": np.full(len(dates), 0.35),
            "market_env_probability_entropy": np.full(len(dates), 0.72),
            "market_env_probability_missing_flag": np.zeros(len(dates)),
            "market_env_trend_axis_score_candidate": np.full(len(dates), 1.0),
            "market_env_volatility_axis_score_candidate": np.full(len(dates), -1.0),
            "market_env_location_axis_score_candidate": np.full(len(dates), 0.2),
            "market_env_transition_axis_score_candidate": np.zeros(len(dates)),
            "market_env_confidence_stability_axis_score_candidate": np.full(len(dates), 0.8),
        }
    )

    helper_env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.6, "buy_step_ratio": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    )
    helper_env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    helper_obs = helper_env._build_state()
    helper_view = build_symbol_market_observation_view(
        data=df,
        current_step=0,
        window_size=20,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        state_standardization_mode="window",
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)

    observation_shape = helper_env.observation_space.shape
    assert observation_shape is not None
    assert helper_obs.shape == tuple(observation_shape)
    np.testing.assert_allclose(helper_obs[: len(helper_market_state)], helper_market_state, rtol=1e-6, atol=1e-6)


def test_seat_portfolio_env_build_state_reuses_symbol_runtime_view_within_single_call(monkeypatch) -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    env._purchase_dates["000001.SZ"] = [(pd.Timestamp("2025-01-10"), 100.0)]
    env._clear_runtime_observation_caches()

    sellable_counter = {"count": 0}
    original_get_sellable_shares = env._get_sellable_shares

    def _wrapped_get_sellable_shares(*args, **kwargs):
        sellable_counter["count"] += 1
        return original_get_sellable_shares(*args, **kwargs)

    monkeypatch.setattr(env, "_get_sellable_shares", _wrapped_get_sellable_shares)

    env._build_state()

    assert sellable_counter["count"] == 1


def test_seat_portfolio_env_supports_multi_asset_observation_and_actions() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str, base: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": np.linspace(base, base + 10.0, len(dates)),
                "high": np.linspace(base + 0.5, base + 10.5, len(dates)),
                "low": np.linspace(base - 0.5, base + 9.5, len(dates)),
                "close": np.linspace(base, base + 10.0, len(dates)),
                "volume": np.full(len(dates), 1000.0),
                "ma5": np.linspace(base, base + 10.0, len(dates)),
                "ma10": np.linspace(base, base + 10.0, len(dates)),
                "ma20": np.linspace(base, base + 10.0, len(dates)),
                "ma60": np.linspace(base, base + 10.0, len(dates)),
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": np.linspace(base, base + 10.0, len(dates)),
                "middleband": np.linspace(base, base + 10.0, len(dates)),
                "lowerband": np.linspace(base, base + 10.0, len(dates)),
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", 10.0),
            "000002.SZ": _df("000002.SZ", 20.0),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert tuple(_require_multi_discrete(env.action_space).nvec.tolist()) == (5, 5)
    assert _as_list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]
    assert obs.shape == env.observation_space.shape

    obs2, reward, terminated, truncated, step_info = env.step(np.asarray([1, 0], dtype=int))
    assert obs2.shape == env.observation_space.shape
    assert isinstance(float(reward), float)
    assert terminated is False
    assert truncated is False
    trades = step_info.get("trades") if isinstance(step_info, dict) else None
    assert isinstance(trades, list)
    assert any(str((t or {}).get("action") or "") == "buy" for t in trades if isinstance(t, dict))


def test_seat_portfolio_env_supports_configurable_target_buckets() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str, base: float) -> pd.DataFrame:
        close = np.linspace(base, base + 5.0, len(dates))
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", 10.0),
            "000002.SZ": _df("000002.SZ", 20.0),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        target_position_buckets=[0.0, 0.1, 0.3, 0.6, 0.85, 1.0],
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert tuple(_require_multi_discrete(env.action_space).nvec.tolist()) == (6, 6)
    assert _as_list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]


def test_seat_portfolio_env_allocates_cash_proportionally_across_buy_requests() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str) -> pd.DataFrame:
        close = np.full(len(dates), 10.0)
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert obs.shape == env.observation_space.shape
    assert _as_list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]

    _obs2, _reward, _terminated, _truncated, step_info = env.step(np.asarray([4, 4], dtype=int))
    trades = [t for t in _as_list(step_info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))]
    assert len(trades) == 2
    values = sorted(float(t.get("value") or 0.0) for t in trades)
    assert abs(_as_float(step_info.get("buy_allocation_scale") or 0.0) - 0.625) < 1e-6
    assert abs(values[0] - 5000.0) < 1e-6
    assert abs(values[1] - 5000.0) < 1e-6
    buy_summary = step_info.get("buy_execution_summary") if isinstance(step_info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 10000.0) < 1e-6
    assert abs(float(buy_summary.get("fill_ratio_total") or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_tracks_avg_cost_and_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [9.49] * (len(dates) - 21), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs1, _reward1, _terminated1, _truncated1, info1 = env.step(np.asarray([4], dtype=int))
    trades1 = [t for t in _as_list(info1.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert trades1
    assert abs(float(env._avg_costs.get("000001.SZ") or 0.0) - 10.0) < 1e-6

    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_pressure = _as_dict(info2.get("risk_pressure_summary") or {})
    runtime_state = _as_dict(info2.get("risk_manager_runtime_state") or {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol") or {})
    row = _as_dict(per_symbol.get("000001.SZ") or {})
    assert bool(runtime_state.get("has_error")) is False
    assert str(row.get("signal") or "") == "stop_loss"
    assert 0.0 < _as_float(row.get("avg_cost") or 0.0) <= 10.0
    assert _as_float(info2.get("risk_pressure_reward_adjustment") or 0.0) > 0.0
    assert float(reward2) < 0.0
    env._current_step += 1
    obs3 = env._build_state()
    seat_summary_count = 13
    seat_summary = obs3[-seat_summary_count:]
    assert float(seat_summary[4] or 0.0) > 0.0
    assert float(seat_summary[10] or 0.0) > 0.0
    slot_context = obs3[-(seat_summary_count + 7):-seat_summary_count]
    assert len(slot_context) == 7
    assert float(slot_context[0] or 0.0) > 0.0
    assert float(slot_context[2] or 0.0) < 0.0
    assert float(slot_context[3] or 0.0) == 1.0
    assert float(slot_context[4] or 0.0) == 0.0
    assert float(slot_context[5] or 0.0) > 0.0
    assert float(slot_context[6] or 0.0) == 0.0


def test_seat_portfolio_env_formal_risk_pressure_uses_trading_policy_stop_loss_threshold() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [9.49] * (len(dates) - 21), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    env.step(np.asarray([4], dtype=int))
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_pressure = _as_dict(info2.get("risk_pressure_summary") if isinstance(info2, dict) else {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol"))
    row = _as_dict(per_symbol.get("000001.SZ"))
    formal_stop_loss = _as_dict(row.get("formal_stop_loss"))
    assert str(risk_pressure.get("risk_pressure_semantics") or "") == "formal_trading_policy_v1"
    assert str(row.get("signal") or "") == "stop_loss"
    assert str(formal_stop_loss.get("severity") or "") == "mild"


def test_seat_portfolio_env_legacy_risk_pressure_alias_is_rejected() -> None:
    import numpy as np

    close = np.asarray([10.0] * 60, dtype=float)
    with pytest.raises(ValueError, match="retired risk_pressure_semantics"):
        _SeatPortfolioEnv(
            symbol_to_df={"000001.SZ": build_env_market_frame(close=close)},
            window_size=20,
            initial_balance=10_000.0,
            trader_id="stable_rl_trainer",
            seed=42,
            seat_symbol_count=1,
            risk_params_override={"max_position_size": 0.8},
            disable_dynamic_risk_scaling=True,
            enable_fundamental=False,
            enable_sector_features=False,
            enable_cyq_features=False,
            risk_pressure_reward_scale=1.0,
            risk_pressure_semantics="risk_manager_fixed_threshold_v1",
        )


def test_seat_portfolio_env_default_risk_pressure_semantics_is_formal() -> None:
    import numpy as np

    close = np.asarray([10.0] * 21 + [9.49] * 39, dtype=float)
    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": build_env_market_frame(close=close)},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    env.step(np.asarray([4], dtype=int))
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))

    risk_pressure = _as_dict(info2.get("risk_pressure_summary") if isinstance(info2, dict) else {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol"))
    row = _as_dict(per_symbol.get("000001.SZ"))
    assert str(risk_pressure.get("risk_pressure_semantics") or "") == "formal_trading_policy_v1"
    assert str(row.get("signal") or "") == "stop_loss"


def test_seat_portfolio_env_forwards_training_policy_snapshot_to_stop_loss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def _fake_stop_loss(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {"signal": "hold", "reason": "test"}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _fake_stop_loss)
    policy_snapshot = {"schema_version": 1, "policy_version": "test_policy_v1"}
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60),
        policy_config_override=policy_snapshot,
    )
    symbol_env = env._get_or_create_symbol_env("000001.SZ")

    signal = env._resolve_risk_signal(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        for_trade=True,
        avg_cost=10.0,
        current_price=9.5,
    )

    assert str(signal.get("signal") or "") == "hold"
    assert len(captured) == 1
    assert captured[0].get("policy_config_override") == policy_snapshot


def test_seat_portfolio_env_forwards_training_policy_snapshot_to_risk_pressure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def _fake_stop_loss(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {"signal": "hold", "reason": "test"}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _fake_stop_loss)
    policy_snapshot = {"schema_version": 1, "policy_version": "test_policy_v1"}
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60),
        policy_config_override=policy_snapshot,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0

    summary, _reward_adjustment = env._build_risk_pressure_summary(
        slot_action_plans=[{"slot_action_kind": "hold", "current_position_ratio": 0.1}]
    )

    stop_loss_count = summary.get("stop_loss_count")
    assert isinstance(stop_loss_count, int)
    assert stop_loss_count == 0
    assert len(captured) == 1
    assert captured[0].get("policy_config_override") == policy_snapshot


def test_seat_portfolio_env_reuses_trade_step_stop_loss_for_risk_pressure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def _fake_stop_loss(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {"signal": "stop_loss", "sell_fraction": 0.5, "reason": "test"}

    monkeypatch.setattr(seat_env_mod, "_evaluate_trading_policy_stop_loss_signal", _fake_stop_loss)
    env = build_single_symbol_env(
        build_env_market_frame(close=[10.0] * 60),
        policy_config_override={"schema_version": 1, "policy_version": "test_policy_v1"},
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    current_price = env._get_step_price(env=symbol_env, current_step=0, for_trade=True)

    first = env._resolve_risk_signal(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        for_trade=True,
        avg_cost=10.0,
        current_price=current_price,
    )
    summary, _reward_adjustment = env._build_risk_pressure_summary(
        slot_action_plans=[{"slot_action_kind": "hold", "current_position_ratio": 0.1}]
    )

    assert str(first.get("signal") or "") == "stop_loss"
    assert _as_int(summary.get("stop_loss_count") or 0) == 1
    assert len(captured) == 1

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._resolve_risk_signal(
        symbol="000001.SZ",
        env=symbol_env,
        current_step=0,
        for_trade=True,
        avg_cost=10.0,
        current_price=current_price,
    )
    assert len(captured) == 2


def test_seat_portfolio_env_reuses_static_tradability_result_across_episodes(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, object]] = []

    def _fake_check_tradability(**kwargs: object) -> dict[str, object]:
        captured.append(dict(kwargs))
        return {
            "is_tradable": True,
            "reasons": ["ready"],
            "details": {"source": "fake"},
        }

    monkeypatch.setattr(seat_env_mod, "_helper_check_symbol_tradability", _fake_check_tradability)
    env = build_single_symbol_env(build_env_market_frame(close=[10.0] * 60))
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    current_date = pd.Timestamp("2025-01-21")

    first = env._check_symbol_tradability(
        symbol="000001.SZ",
        side="buy",
        current_step=0,
        current_date=current_date,
        for_trade=True,
    )
    first["details"] = {"source": "mutated"}
    second = env._check_symbol_tradability(
        symbol="000001.SZ",
        side="buy",
        current_step=0,
        current_date=current_date,
        for_trade=True,
    )

    assert len(captured) == 1
    assert _as_dict(second.get("details")) == {"source": "fake"}

    env.reset(seed=2, options={"fixed_active_symbols": ["000001.SZ"]})
    env._check_symbol_tradability(
        symbol="000001.SZ",
        side="buy",
        current_step=0,
        current_date=current_date,
        for_trade=True,
    )
    assert len(captured) == 1


def test_seat_portfolio_env_formal_semantics_suppresses_legacy_take_profit_pressure() -> None:
    import numpy as np

    close = np.full(60, 12.0, dtype=float)
    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": build_env_market_frame(close=close)},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.apply_live_runtime_state(
        balance_cash=8_800.0,
        positions={"000001.SZ": 100.0},
        avg_costs={"000001.SZ": 10.0},
        purchase_dates={"000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)]},
        current_step=0,
    )

    symbol_views = env._collect_state_symbol_views(current_step=int(env._current_step), for_trade=False)
    view = dict(symbol_views[0])
    assert _as_float(view.get("pnl_ratio") or 0.0) > 0.0
    assert str(view.get("signal") or "") == "hold"
    assert _as_float(view.get("take_profit_progress_ratio") or 0.0) == 0.0


def test_seat_portfolio_env_sell_priority_uses_formal_stop_loss_semantics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 9.49)
    close_hold = np.full(len(dates), 9.60)

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": build_env_market_frame(symbol="000001.SZ", close=close_stop),
            "000002.SZ": build_env_market_frame(symbol="000002.SZ", close=close_hold),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))

    summary = _as_dict(info.get("sell_priority_summary") if isinstance(info, dict) else {})
    sell_trades = [
        t
        for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))
    ]
    assert str(sell_trades[0].get("symbol") or "") == "000001.SZ"
    assert str(sell_trades[0].get("sell_priority_signal") or "") == "stop_loss"
    assert _as_list(summary.get("ordered_signals") or [])[:2] == ["stop_loss", "hold"]


def test_seat_portfolio_env_formal_stop_loss_uses_market_env_multiplier() -> None:
    import numpy as np

    close = np.full(60, 9.49)
    df = build_env_market_frame(symbol="000001.SZ", close=close)
    df["market_env_prob_high_volatility"] = 0.05
    df["market_env_prob_low_volatility"] = 0.80
    df["market_env_prob_trend_up"] = 0.05
    df["market_env_prob_trend_down"] = 0.05
    df["market_env_prob_neutral"] = 0.05

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))

    risk_pressure = _as_dict(info.get("risk_pressure_summary") if isinstance(info, dict) else {})
    per_symbol = _as_dict(risk_pressure.get("per_symbol"))
    row = _as_dict(per_symbol.get("000001.SZ"))
    formal_stop_loss = _as_dict(row.get("formal_stop_loss"))
    assert str(row.get("signal") or "") == "hold"
    assert str(formal_stop_loss.get("market_env") or "") == "low_volatility"
    assert _as_float(formal_stop_loss.get("threshold_multiplier") or 0.0) == 1.1
    assert str(formal_stop_loss.get("reason") or "") == "below_threshold"


def test_build_latest_seat_shadow_observation_returns_runtime_risk_status() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * len(dates), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    obs, risk_meta, active_symbols = _build_latest_seat_shadow_observation(
        symbol_to_df={"000001.SZ": df},
        target_symbol="000001.SZ",
        seat_symbol_count=1,
        action_space_family="bucketed_target_position",
        target_position_buckets=[0.0, 0.5, 1.0],
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        risk_params_override={"max_position_size": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        enable_market_env_features=False,
        enable_market_env_probe_features=False,
        enable_stock_behavior_features=False,
        fundamental_analyzer=None,
        fundamental_config=None,
        state_standardization_mode="window",
    )

    assert obs is not None
    assert active_symbols == ["000001.SZ"]
    assert str(risk_meta.get("runtime_state_status") or "") == "updated"


def test_seat_portfolio_env_runtime_risk_meta_preserves_override_and_error_trace() -> None:
    import numpy as np

    class _FailingRiskManager:
        def __init__(self) -> None:
            self.call_count = 0

        def get_trader_risk_params(self, _trader_id: str) -> dict:
            self.call_count += 1
            if self.call_count == 1:
                return {
                    "max_position_size": 0.8,
                    "buy_step_ratio": 0.1,
                    "stop_loss_threshold": 0.06,
                    "take_profit_threshold": 0.15,
                }
            raise RuntimeError("risk_params_unavailable")

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.37, "buy_step_ratio": 0.23},
        risk_manager=_FailingRiskManager(),
        disable_dynamic_risk_scaling=False,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    assert "stop_loss_threshold" not in symbol_env.risk_params
    assert "take_profit_threshold" not in symbol_env.risk_params
    runtime_meta = rl_runtime._extract_runtime_risk_meta_from_env(symbol_env)
    assert runtime_meta["max_position_size"] == 0.37
    assert runtime_meta["buy_step_ratio"] == 0.23
    assert runtime_meta["runtime_state_status"] == "error"
    assert "risk_params_unavailable" in str(runtime_meta["runtime_state_error"])
    assert "missing_required_risk_thresholds" in str(runtime_meta["runtime_state_error"])

    summary = env._build_runtime_risk_manager_state_summary()
    assert bool(summary["has_error"]) is True
    per_symbol = _as_dict(summary["per_symbol"])
    symbol_summary = _as_dict(per_symbol["000001.SZ"])
    assert symbol_summary.get("status") == "error"
    assert "risk_params_unavailable" in str(symbol_summary.get("error") or "")


def test_seat_portfolio_env_runtime_risk_meta_fails_closed_when_thresholds_missing() -> None:
    import numpy as np

    class _MissingThresholdRiskManager:
        def get_trader_risk_params(self, _trader_id: str) -> dict:
            return {"max_position_size": 0.8}

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_manager=_MissingThresholdRiskManager(),
        disable_dynamic_risk_scaling=False,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    runtime_meta = rl_runtime._extract_runtime_risk_meta_from_env(symbol_env)
    assert runtime_meta["runtime_state_status"] == "error"
    assert "missing_required_risk_thresholds" in str(runtime_meta["runtime_state_error"])

    summary = env._build_runtime_risk_manager_state_summary()
    assert bool(summary["has_error"]) is True
    per_symbol = _as_dict(summary["per_symbol"])
    symbol_summary = _as_dict(per_symbol["000001.SZ"])
    assert symbol_summary.get("status") == "error"
    assert "missing_required_risk_thresholds" in str(symbol_summary.get("error") or "")


def test_seat_portfolio_env_continuous_target_ratio_uses_runtime_max_position_size() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.37, "buy_step_ratio": 0.23},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0.6], dtype=np.float32))
    raw_ratios = _as_list(info.get("slot_target_position_ratio_raws") or [])
    target_ratios = _as_list(info.get("slot_target_position_ratios") or [])
    assert len(raw_ratios) == 1
    assert len(target_ratios) == 1
    assert abs(_as_float(raw_ratios[0]) - 0.6) < 1e-6
    assert abs(_as_float(target_ratios[0]) - (0.37 * 0.6)) < 1e-6


def test_learning_fields_shadow_intended_target_uses_runtime_risk_metadata(tmp_path) -> None:
    import numpy as np

    class _TargetBucketModel:
        def predict(self, _obs, deterministic: bool = True):
            return np.asarray([2], dtype=int), None

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    out_path = tmp_path / "learning_fields_shadow.json"

    summary = rl_runtime._build_learning_fields_shadow_artifact(
        model=cast(BaseAlgorithm, _TargetBucketModel()),
        symbol_to_df={"000001.SZ": df},
        trader_type="stable",
        run_id="risk-meta-test",
        as_of_date="2025-03-01",
        manifest_path=tmp_path / "manifest.json",
        out_path=out_path,
        artifact_id="artifact-risk-meta-test",
        initial_balance=10_000.0,
        window_size=20,
        risk_params_override={"max_position_size": 0.37, "buy_step_ratio": 0.23},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        enable_market_env_features=False,
        enable_market_env_probe_features=False,
        enable_stock_behavior_features=False,
        fundamental_analyzer=None,
        fundamental_config=None,
        state_standardization_mode="window",
        ready_for_learned_fields=True,
        blocked_reasons=[],
        env_family="seat_portfolio_v1",
        seat_symbol_count=1,
        action_space_family="bucketed_target_position",
        seat_target_position_buckets=[0.0, 0.5, 1.0],
    )

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    row = payload["symbols"]["000001.SZ"]
    assert summary["status"] == "success"
    assert row["target_bucket_id"] == 2
    assert row["target_bucket_ratio"] == 1.0
    assert abs(float(row["local_intended_target_position_before_position_sizing"]) - 0.37) < 1e-6
    assert row["max_position_size"] == 0.37
    assert row["buy_step_ratio"] == 0.23


def test_seat_portfolio_env_summarizes_sellable_and_locked_position_ratios() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    current_date = env._get_step_date(
        env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=int(env._current_step),
        for_trade=False,
    )
    assert current_date is not None
    env._balance = 0.0
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2024-12-31"), 100.0)],
        "000002.SZ": [(pd.Timestamp(current_date), 100.0)],
    }

    obs = env._build_state()
    seat_summary = obs[-13:]
    assert abs(float(seat_summary[4] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary[5] or 0.0) - 0.5) < 1e-6


def test_seat_portfolio_env_summarizes_position_concentration() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._balance = 0.0
    env._positions = {"000001.SZ": 150.0, "000002.SZ": 50.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2024-12-31"), 150.0)],
        "000002.SZ": [(pd.Timestamp("2024-12-31"), 50.0)],
    }

    obs = env._build_state()
    seat_summary = obs[-13:]
    assert abs(float(seat_summary[6] or 0.0) - 0.75) < 1e-6
    assert abs(float(seat_summary[7] or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_summarizes_cash_reserve_surplus_and_gap() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close_stop,
                "high": close_stop,
                "low": close_stop,
                "close": close_stop,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close_stop,
                "ma10": close_stop,
                "ma20": close_stop,
                "ma60": close_stop,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close_stop,
                "middleband": close_stop,
                "lowerband": close_stop,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": _df("000001.SZ")},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-31"), 100.0)]}
    env._balance = 0.0
    env._current_step = 4

    obs_gap = env._build_state()
    seat_summary_gap = obs_gap[-13:]
    assert abs(float(seat_summary_gap[10] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary_gap[11] or 0.0) - 0.0) < 1e-6
    assert abs(float(seat_summary_gap[12] or 0.0) - 0.5) < 1e-6

    env._balance = 1000.0
    obs_surplus = env._build_state()
    seat_summary_surplus = obs_surplus[-13:]
    expected_cash_ratio = float(1000.0 / (1000.0 + 800.0))
    expected_surplus = float(max(0.0, expected_cash_ratio - 0.5))
    assert abs(float(seat_summary_surplus[10] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary_surplus[11] or 0.0) - expected_surplus) < 1e-6
    assert abs(float(seat_summary_surplus[12] or 0.0) - 0.0) < 1e-6


def test_seat_portfolio_env_rewards_de_risking_under_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [8.0] * (len(dates) - 21), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    env.step(np.asarray([4], dtype=int))
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), float(env._positions.get("000001.SZ") or 0.0))]}
    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([1], dtype=int))
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("de_risking_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("holding_risk_count") or 0) == 0
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 0
    assert float((stop_loss_summary or {}).get("avg_de_risk_ratio") or 0.0) >= 0.70
    assert _as_float(info2.get("risk_pressure_reward_adjustment") or 0.0) > 0.0
    assert float(reward2) > -1.0


def test_seat_portfolio_env_formal_stop_loss_prioritizes_before_rebalance() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 8.0)
    close_tp = np.full(len(dates), 12.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_tp),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_semantics="formal_trading_policy_v1",
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    sell_trades = [t for t in _as_list(info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))]
    assert len(sell_trades) == 2
    assert str(sell_trades[0].get("symbol") or "") == "000001.SZ"
    assert str(sell_trades[0].get("sell_priority_signal") or "") == "stop_loss"
    summary = _as_dict(info.get("sell_priority_summary") or {})
    assert _as_list(summary.get("ordered_symbols") or [])[:2] == ["000001.SZ", "000002.SZ"]
    assert _as_list(summary.get("ordered_signals") or [])[:2] == ["stop_loss", "hold"]
    risk_pressure = _as_dict(info.get("risk_pressure_summary") or {})
    assert str(risk_pressure.get("risk_pressure_semantics") or "") == "formal_trading_policy_v1"


def test_seat_portfolio_env_reports_sell_execution_summary_and_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 8.0)
    close_tp = np.full(len(dates), 12.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_tp),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    assert terminated is True

    summary = info.get("sell_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    assert int(summary.get("sell_trade_count") or 0) == 2
    by_signal = _as_dict(summary.get("by_signal"))
    assert _as_int(by_signal.get("stop_loss") or 0) == 1
    assert _as_int(by_signal.get("take_profit") or 0) == 0
    assert _as_int(by_signal.get("rebalance") or 0) == 1
    assert float(summary.get("stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert summary.get("take_profit_realized_pnl_ratio_mean") is None
    assert float(summary.get("rebalance_realized_pnl_ratio_mean") or 0.0) > 0.0

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("sell_trade_count") or 0) == 2
    assert int(episode_metrics.get("sell_stop_loss_count") or 0) == 1
    assert int(episode_metrics.get("sell_take_profit_count") or 0) == 0
    assert int(episode_metrics.get("sell_rebalance_count") or 0) == 1
    assert float(episode_metrics.get("sell_stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert episode_metrics.get("sell_take_profit_realized_pnl_ratio_mean") is None
    assert float(episode_metrics.get("sell_rebalance_realized_pnl_ratio_mean") or 0.0) > 0.0
    assert float(episode_metrics.get("avg_holding_period") or 0.0) > 0.0
    assert int(episode_metrics.get("position_holding_days_sample_count") or 0) >= 2
    daily_path = episode_metrics.get("daily_profitability_after_fee_path")
    assert isinstance(daily_path, list)
    assert len(daily_path) >= 1
    risk_response = _as_dict(info.get("risk_response_summary") if isinstance(info, dict) else {})
    by_signal_response = _as_dict(risk_response.get("by_signal"))
    stop_loss_response = _as_dict(by_signal_response.get("stop_loss"))
    assert _as_int(stop_loss_response.get("seen_count") or 0) == 1
    assert _as_int(stop_loss_response.get("de_risking_count") or 0) == 1
    episode_risk_response = _as_dict(episode_metrics.get("risk_response_summary"))
    episode_by_signal_response = _as_dict(episode_risk_response.get("by_signal"))
    episode_stop_loss_response = _as_dict(episode_by_signal_response.get("stop_loss"))
    episode_take_profit_response = _as_dict(episode_by_signal_response.get("take_profit"))
    assert _as_int(episode_stop_loss_response.get("seen_count") or 0) == 1
    assert _as_int(episode_take_profit_response.get("seen_count") or 0) == 0


def test_seat_portfolio_env_prevents_adding_risk_under_formal_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 21 + [8.0] * (len(dates) - 21), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.step(np.asarray([4], dtype=int))
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), float(env._positions.get("000001.SZ") or 0.0))]}
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        trade
        for trade in _as_list(info2.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "buy" and bool(trade.get("executed"))
    ]
    sell_trades = [
        trade
        for trade in _as_list(info2.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "sell" and bool(trade.get("executed"))
    ]
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("de_risking_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 0
    assert buy_trades == []
    assert len(sell_trades) == 1


def test_seat_portfolio_env_keeps_buy_action_without_formal_stop_loss_pressure() -> None:
    import numpy as np

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": build_env_market_frame(close=np.full(60, 10.0))},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), 100.0)]}
    env._balance = 9_000.0

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))

    buy_trades = [
        trade
        for trade in _as_list(info.get("trades") or [])
        if isinstance(trade, dict) and str(trade.get("action") or "") == "buy" and bool(trade.get("executed"))
    ]
    assert len(buy_trades) == 1
    risk_response = _as_dict(info.get("risk_response_summary"))
    stop_loss_summary = _as_dict(_as_dict(risk_response.get("by_signal")).get("stop_loss"))
    assert _as_int(stop_loss_summary.get("seen_count") or 0) == 0


def test_seat_portfolio_env_reports_buy_execution_summary_in_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([4, 4], dtype=int))
    assert terminated is True

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("buy_request_count") or 0) == 2
    assert int(episode_metrics.get("buy_trade_count") or 0) == 2
    assert int(episode_metrics.get("buy_partial_fill_count") or 0) == 2
    assert int(episode_metrics.get("buy_zero_fill_count") or 0) == 0
    assert int(episode_metrics.get("buy_lot_size_adjusted_count") or 0) == 0
    assert int(episode_metrics.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(episode_metrics.get("buy_requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_executed_value_total") or 0.0) - 10000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_fill_ratio_total") or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_reports_bucket_action_summary_in_info_and_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    assert terminated is True
    assert _as_list(info.get("slot_target_bucket_ids") or []) == [0, 4]

    summary = info.get("bucket_action_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    counts = summary.get("bucket_action_counts") if isinstance(summary.get("bucket_action_counts"), dict) else {}
    rates = summary.get("bucket_action_rates") if isinstance(summary.get("bucket_action_rates"), dict) else {}
    assert int(summary.get("configured_bucket_count") or 0) == 5
    assert list(summary.get("configured_target_position_buckets") or []) == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert int(summary.get("bucket_action_total") or 0) == 2
    assert int((counts or {}).get("bucket_0") or 0) == 1
    assert int((counts or {}).get("bucket_4") or 0) == 1
    assert abs(float((rates or {}).get("bucket_0") or 0.0) - 0.5) < 1e-6
    assert abs(float((rates or {}).get("bucket_4") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("zero_bucket_rate") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("top_bucket_rate") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("edge_bucket_rate") or 0.0) - 1.0) < 1e-6
    assert abs(float(summary.get("non_edge_bucket_rate") or 0.0) - 0.0) < 1e-6
    assert int(summary.get("distinct_bucket_count") or 0) == 2
    assert abs(float(summary.get("avg_target_bucket_id") or 0.0) - 2.0) < 1e-6
    assert abs(float(summary.get("avg_target_position_ratio") or 0.0) - 0.4) < 1e-6
    assert bool(summary.get("bucket_saturation_suspected")) is False

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    episode_summary = (
        episode_metrics.get("bucket_action_summary")
        if isinstance(episode_metrics.get("bucket_action_summary"), dict)
        else {}
    )
    assert isinstance(episode_summary, dict)
    assert int(episode_summary.get("bucket_action_total") or 0) == 2
    assert abs(float(episode_summary.get("avg_target_position_ratio") or 0.0) - 0.4) < 1e-6


def test_seat_portfolio_env_supports_continuous_target_position_actions() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    _obs0, reset_info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    action_shape = _require_box(env.action_space).shape
    assert action_shape is not None
    assert tuple(action_shape) == (2,)
    assert str(reset_info.get("action_space_family") or "") == "continuous_target_position"

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0.5, 1.0], dtype=np.float32))
    assert terminated is True
    assert str(info.get("action_space_family") or "") == "continuous_target_position"
    assert _as_list(info.get("slot_target_bucket_ids") or []) == []
    assert "bucket_action_summary" not in info
    raw_ratios = _as_list(info.get("slot_target_position_ratio_raws") or [])
    target_ratios = _as_list(info.get("slot_target_position_ratios") or [])
    assert len(raw_ratios) == 2
    assert len(target_ratios) == 2
    assert abs(_as_float(raw_ratios[0]) - 0.5) < 1e-6
    assert abs(_as_float(raw_ratios[1]) - 1.0) < 1e-6
    assert abs(_as_float(target_ratios[0]) - 0.4) < 1e-6
    assert abs(_as_float(target_ratios[1]) - 0.8) < 1e-6

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert "bucket_action_summary" not in episode_metrics


def test_seat_portfolio_env_continuous_buy_blocks_sub_lot_request() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0.1], dtype=np.float32))
    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "lot_size_blocked"
    assert abs(float(buy_trades[0].get("requested_buy_value") or 0.0) - 200.0) < 1e-5
    assert abs(float(buy_trades[0].get("requested_buy_shares") or 0.0) - 20.0) < 1e-5
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6
    assert abs(float(env._balance) - 10_000.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 1
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 200.0) < 1e-5
    assert abs(float(buy_summary.get("executed_value_total") or 0.0)) < 1e-6


def test_build_action_space_identity_surfaces_continuous_edge_breakdown() -> None:
    out = _build_action_space_identity(
        env_family="seat_portfolio_v1",
        action_space_family="continuous_target_position",
        continuous_action_usage={
            "boundary_hit_rate": 0.7,
            "lower_boundary_hit_rate": 0.3,
            "upper_boundary_hit_rate": 0.4,
            "non_boundary_rate": 0.3,
            "avg_target_position_ratio": 0.42,
            "avg_target_position_delta_abs": 0.18,
        },
    )

    assert isinstance(out, dict)
    assert str(out.get("family") or "") == "continuous_target_position"
    assert abs(_as_float(out.get("boundary_hit_rate") or 0.0) - 0.7) < 1e-6
    assert abs(_as_float(out.get("lower_boundary_hit_rate") or 0.0) - 0.3) < 1e-6
    assert abs(_as_float(out.get("upper_boundary_hit_rate") or 0.0) - 0.4) < 1e-6
    assert abs(_as_float(out.get("non_boundary_rate") or 0.0) - 0.3) < 1e-6
    summary_line = str(out.get("summary_line") or "")
    assert "贴0边占比=30.0%" in summary_line
    assert "贴1边占比=40.0%" in summary_line
    assert "中间仓位占比=30.0%" in summary_line


def test_seat_portfolio_env_buy_rounds_down_to_a_share_lot_size() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=1_500.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == 120.0
    assert float(buy_trades[0].get("shares") or 0.0) == 100.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 500.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 1000.0) < 1e-6


def test_seat_portfolio_env_blocks_buy_when_less_than_one_a_share_lot() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=900.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "lot_size_blocked"
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == 72.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6
    assert abs(float(env._balance) - 900.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 1


def test_seat_portfolio_env_reallocates_leftover_cash_after_lot_rounding() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 1.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=350.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4, 4], dtype=int))
    trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(trades) == 3
    reallocated = [t for t in trades if bool(t.get("buy_reallocation_fill"))]
    assert len(reallocated) == 1
    assert str(reallocated[0].get("symbol") or "") == "000001.SZ"
    assert float(reallocated[0].get("value") or 0.0) == 100.0
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 200.0) < 1e-6
    assert abs(float(env._positions.get("000002.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 50.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 2
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert int(buy_summary.get("buy_reallocation_fill_count") or 0) == 1
    assert abs(float(buy_summary.get("buy_reallocated_value_total") or 0.0) - 100.0) < 1e-6
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 560.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 300.0) < 1e-6


def test_continuous_buy_preserves_and_blocks_each_sub_lot_intent() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
            "000003.SZ": _df("000003.SZ"),
        },
        window_size=20,
        initial_balance=1_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=3,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 1.0},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(
        np.asarray([0.4, 0.2, 0.9], dtype=np.float32)
    )
    buy_trades = [
        t
        for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 3
    assert all(not bool(trade.get("executed")) for trade in buy_trades)
    assert all(str(trade.get("reason") or "") == "lot_size_blocked" for trade in buy_trades)
    assert {str(trade.get("symbol") or "") for trade in buy_trades} == {
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
    }

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 3
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 3
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 3
    assert int(buy_summary.get("buy_reallocation_fill_count") or 0) == 0


def test_seat_portfolio_env_blocks_buy_when_limit_up(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    monkeypatch.setattr(mod, "load_suspend_snapshot", lambda _trade_date: set())
    monkeypatch.setattr(
        mod,
        "load_stk_limit_snapshot",
        lambda _trade_date: {"000001.SZ": {"up_limit": 10.0, "down_limit": 9.0}},
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "limit_up_block_buy"
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6


def test_seat_portfolio_env_reuses_tradability_snapshot_cache_across_reset(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    calls: dict[str, int] = {"suspend": 0, "limit": 0}

    def _load_suspend(_trade_date):
        calls["suspend"] += 1
        return set()

    def _load_limit(_trade_date):
        calls["limit"] += 1
        return {}

    monkeypatch.setattr(mod, "load_suspend_snapshot", _load_suspend)
    monkeypatch.setattr(mod, "load_stk_limit_snapshot", _load_limit)

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.step(np.asarray([2], dtype=int))
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.step(np.asarray([2], dtype=int))

    assert calls == {"suspend": 1, "limit": 1}


def test_seat_portfolio_env_blocks_sell_when_suspended(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    monkeypatch.setattr(mod, "load_suspend_snapshot", lambda _trade_date: {"000001.SZ"})
    monkeypatch.setattr(mod, "load_stk_limit_snapshot", lambda _trade_date: {})

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)]}

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))
    sell_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell"
    ]
    assert len(sell_trades) == 1
    assert bool(sell_trades[0].get("executed")) is False
    assert str(sell_trades[0].get("reason") or "") == "suspended_snapshot"
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6


def test_seat_portfolio_env_only_sells_preexisting_lot_under_t_plus_1() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 200.0}
    env._avg_costs = {"000001.SZ": 10.0}
    next_trade_date = env._get_step_date(
        env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=1,
        for_trade=True,
    )
    assert next_trade_date is not None
    env._purchase_dates = {
        "000001.SZ": [
            (pd.Timestamp("2025-01-05"), 100.0),
            (pd.Timestamp(next_trade_date), 100.0),
        ]
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))
    sell_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))
    ]
    assert len(sell_trades) == 1
    assert abs(float(sell_trades[0].get("shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(sell_trades[0].get("sellable_shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    remaining_lots = list(env._purchase_dates.get("000001.SZ") or [])
    assert len(remaining_lots) == 1
    assert pd.Timestamp(remaining_lots[0][0]) == pd.Timestamp(next_trade_date)
    assert abs(float(remaining_lots[0][1] or 0.0) - 100.0) < 1e-6


def test_seat_portfolio_env_reports_cash_reserve_hint_when_stop_loss_pressure_blocks_exit() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    close_buy = np.full(len(dates), 10.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_buy),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 0.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 0.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-23"), 100.0)],
        "000002.SZ": [],
    }
    env._current_step = 2

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    controls = info.get("buy_side_risk_controls") if isinstance(info, dict) else {}
    assert isinstance(controls, dict)
    assert str(controls.get("mode") or "") == "diagnostic_only"
    assert float(controls.get("cash_reserve_ratio") or 0.0) >= 0.20
    assert _as_float(info.get("buy_allocation_scale") or 0.0) == _as_float(info.get("buy_base_allocation_scale") or 0.0)
    episode_metrics = env.get_performance_metrics()
    cash_reserve_summary = episode_metrics.get("cash_reserve_summary") if isinstance(episode_metrics, dict) else {}
    assert isinstance(cash_reserve_summary, dict)
    assert int(cash_reserve_summary.get("pressured_step_count") or 0) >= 1
    assert float(cash_reserve_summary.get("cash_reserve_ratio_mean") or 0.0) >= 0.20
    assert float(cash_reserve_summary.get("reserved_cash_target_mean") or 0.0) >= 0.0
    assert float(cash_reserve_summary.get("deployable_cash_target_hint_mean") or 0.0) >= 0.0

    buy_trades = [
        t for t in _as_list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("value") or 0.0) <= float(buy_trades[0].get("requested_buy_value") or 0.0)
    assert float(buy_trades[0].get("shares") or 0.0) % 100.0 == 0.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100

    candidate_env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_buy),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        buy_execution_projection_mode="risk_reserve_shared_projection_candidate_v1",
    )
    candidate_env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    candidate_env._positions = {"000001.SZ": 100.0, "000002.SZ": 0.0}
    candidate_env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 0.0}
    candidate_env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-23"), 100.0)],
        "000002.SZ": [],
    }
    candidate_env._current_step = 2

    _obs, _reward, _terminated, _truncated, candidate_info = candidate_env.step(np.asarray([0, 4], dtype=int))
    candidate_controls = candidate_info.get("buy_side_risk_controls") if isinstance(candidate_info, dict) else {}
    assert isinstance(candidate_controls, dict)
    assert str(candidate_controls.get("mode") or "") == "risk_reserve_shared_projection"
    assert str(candidate_controls.get("projection_mode") or "") == "risk_reserve_shared_projection_candidate_v1"
    reserved_cash_target = _as_float(candidate_controls.get("reserved_cash_target") or 0.0)
    assert reserved_cash_target > 0.0
    assert float(candidate_env._balance) + 1e-6 >= reserved_cash_target
    assert float(candidate_env._balance) > float(env._balance)


def test_step_cyclic_active_symbol_permutation_rotates_only_after_action() -> None:
    frames = {
        "000001.SZ": build_env_market_frame(close=np.full(60, 10.0), symbol="000001.SZ"),
        "000002.SZ": build_env_market_frame(close=np.full(60, 11.0), symbol="000002.SZ"),
    }
    fixed_symbols = ["000001.SZ", "000002.SZ"]
    action = np.asarray([0.0, 0.0], dtype=np.float32)

    static_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
    )
    static_env.reset(seed=1, options={"fixed_active_symbols": fixed_symbols})
    static_env.step(action)
    assert static_env._active_symbols == fixed_symbols

    cyclic_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=10_000.0,
        trader_id="explorer_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        active_symbol_permutation_policy="step_cyclic_v1",
    )
    _obs, reset_info = cyclic_env.reset(seed=1, options={"fixed_active_symbols": fixed_symbols})
    assert reset_info["symbols"] == fixed_symbols

    cyclic_env.step(action)
    assert cyclic_env._active_symbols == list(reversed(fixed_symbols))
    cyclic_env.step(action)
    assert cyclic_env._active_symbols == fixed_symbols


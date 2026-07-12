"""
Path: tests/zservices/training/test_rl_training_runtime_env.py
File: test_rl_training_runtime_env.py
Role: environment, action-space, and execution-summary coverage for trader RL training runtime
"""

from __future__ import annotations

import json
from typing import cast

import pandas as pd
import pytest
from gymnasium import spaces
from stable_baselines3.common.base_class import BaseAlgorithm

import zservices.training.rl_training_runtime as rl_runtime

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
    assert float(reward2) != 0.0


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


def test_seat_portfolio_env_reuses_market_state_cache_within_same_step(monkeypatch) -> None:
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
    assert call_counter["count"] == 1

    env._current_step = 1
    env._build_state()
    assert call_counter["count"] == 2


def test_seat_portfolio_env_does_not_zero_fill_market_observation_failure(monkeypatch) -> None:
    import numpy as np

    df = build_env_market_frame(close=np.full(80, 10.0))

    def _raise_market_observation_error(*_args, **_kwargs):
        raise RuntimeError("market_observation_fixture_error")

    monkeypatch.setattr(
        rl_runtime,
        "build_symbol_market_observation_view",
        _raise_market_observation_error,
    )

    with pytest.raises(RuntimeError, match="rl_market_observation_build_failed"):
        build_single_symbol_env(df)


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
    close = np.asarray([10.0] * 22 + [9.49] * (len(dates) - 22), dtype=float)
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
    close = np.asarray([10.0] * 22 + [9.49] * (len(dates) - 22), dtype=float)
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

    close = np.asarray([10.0] * 22 + [9.49] * 38, dtype=float)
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
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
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
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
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


def test_seat_portfolio_env_continuous_buy_guard_lifts_sub_lot_request_to_min_executable_lot() -> None:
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
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert abs(float(buy_trades[0].get("requested_buy_value") or 0.0) - 1000.0) < 1e-6
    assert abs(float(buy_trades[0].get("requested_buy_shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(buy_trades[0].get("shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 9000.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_trade_count") or 0) == 1
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 1000.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 1000.0) < 1e-6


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


def test_continuous_buy_prunes_weaker_guarded_sub_lot_intents() -> None:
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
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert str(buy_trades[0].get("symbol") or "") == "000003.SZ"
    assert bool(buy_trades[0].get("buy_reallocation_fill")) is False
    assert abs(float(buy_trades[0].get("value") or 0.0) - 1000.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 1
    assert int(buy_summary.get("buy_trade_count") or 0) == 1
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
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
    env._current_step = 1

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


"""
文件路径：tests/zservices/training/test_rl_training_runtime_reward_candidate_packs.py
文件名：test_rl_training_runtime_reward_candidate_packs.py
文件职责：覆盖 reward_candidate 研究 pack 的最小注入契约，确保研究 pack 只影响研究车道元数据与 shaping 参数，不改正式 baseline。
"""

from __future__ import annotations

from zservices.training.rl_training_runtime_metadata import _apply_reward_candidate_pack_overrides


def test_apply_reward_candidate_pack_overrides_for_opportunistic_v2a() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v2a",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    assert out["pack_id"] == "opportunistic_reward_regression_v2a"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.011
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "opportunistic_reward_regression_v2a"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "opportunistic"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.30,
        "h10": 0.50,
        "h20": 0.20,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.42
    assert reward_cfg["extension_gate"]["min_unrealized_pnl_ratio"] == 0.08
    assert reward_cfg["early_peak_decay_guard"]["penalty"] == 0.024


def test_apply_reward_candidate_pack_overrides_v2a_respects_target_trader() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v2a",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "target_trader_mismatch"
    assert "algo_overrides" not in meta
    assert "reward_shaping_config" not in meta


def test_apply_reward_candidate_pack_overrides_for_opportunistic_v2a1() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v2a1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    assert out["pack_id"] == "opportunistic_reward_regression_v2a1"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.011
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "opportunistic_reward_regression_v2a1"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "opportunistic"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.25,
        "h10": 0.60,
        "h20": 0.15,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.34
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.06,
        "min_take_profit_progress_ratio": 0.48,
        "max_retrace_from_peak_ratio": 0.30,
        "bonus": 0.012,
    }
    assert reward_cfg["early_peak_decay_guard"] == {
        "min_peak_pnl_ratio": 0.06,
        "min_drawdown_from_peak_ratio": 0.05,
        "penalty": 0.020,
    }


def test_apply_reward_candidate_pack_overrides_for_opportunistic_position_weighted_return() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_position_weighted_return_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "opportunistic_position_weighted_return_candidate_v1"
    assert reward_cfg["pack_style"] == "position_weighted_multi_horizon_return_candidate"
    assert reward_cfg["multi_horizon_return_aggregation"] == "position_weighted_v1"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.25,
        "h10": 0.60,
        "h20": 0.15,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.34


def test_apply_reward_candidate_pack_overrides_for_opportunistic_position_weighted_guard_scale() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_position_weighted_guard_scale_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert (
        reward_cfg["pack_id"]
        == "opportunistic_position_weighted_guard_scale_candidate_v1"
    )
    assert reward_cfg["pack_style"] == "position_weighted_guard_scale_candidate"
    assert reward_cfg["multi_horizon_return_aggregation"] == "position_weighted_v1"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.25,
        "h10": 0.60,
        "h20": 0.15,
    }
    assert reward_cfg["early_peak_decay_guard"] == {
        "min_peak_pnl_ratio": 0.06,
        "min_drawdown_from_peak_ratio": 0.05,
        "penalty": 0.004,
    }


def test_apply_reward_candidate_pack_overrides_for_opportunistic_portfolio_exposure_return() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_portfolio_exposure_return_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_style"] == (
        "portfolio_exposure_weighted_multi_horizon_return_candidate"
    )
    assert reward_cfg["multi_horizon_return_aggregation"] == (
        "portfolio_exposure_weighted_v1"
    )
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.25,
        "h10": 0.60,
        "h20": 0.15,
    }


def test_apply_reward_candidate_pack_overrides_for_opportunistic_future_peak_guard_off() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_future_peak_guard_off_candidate_v1",
        "reward_shaping_config": {
            "early_peak_decay_guard": {
                "min_peak_pnl_ratio": 0.06,
                "min_drawdown_from_peak_ratio": 0.05,
                "penalty": 0.020,
            },
            "false_breakout_penalty": {
                "min_peak_pnl_ratio": 0.08,
                "min_drawdown_from_peak_ratio": 0.06,
                "penalty": 0.0024,
            },
        },
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "opportunistic_future_peak_guard_off_candidate_v1"
    assert reward_cfg["pack_style"] == "future_peak_guard_off_candidate"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.25,
        "h10": 0.60,
        "h20": 0.15,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.34
    assert reward_cfg["early_peak_decay_guard"] == {}
    assert reward_cfg["false_breakout_penalty"] == {
        "min_peak_pnl_ratio": 0.08,
        "min_drawdown_from_peak_ratio": 0.06,
        "penalty": 0.0024,
    }


def test_apply_reward_candidate_pack_overrides_for_opportunistic_future_peak_retrace_maturity() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_future_peak_retrace_maturity_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_style"] == "future_peak_retrace_maturity_candidate"
    assert reward_cfg["future_peak_maturity_mode"] == "strict_weighted_horizons_v1"
    assert reward_cfg["early_peak_decay_guard"] == {}
    assert reward_cfg["false_breakout_penalty"] == {
        "min_peak_pnl_ratio": 0.08,
        "min_drawdown_from_peak_ratio": 0.06,
        "penalty": 0.0024,
    }


def test_apply_reward_candidate_pack_overrides_for_opportunistic_short_horizon_capture() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_short_horizon_capture_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="opportunistic")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_style"] == "short_horizon_capture_candidate"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.60,
        "h10": 0.25,
        "h20": 0.15,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.34


def test_apply_reward_candidate_pack_overrides_for_stable_v1() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "stable_reward_regression_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "applied"
    assert out["pack_id"] == "stable_reward_regression_v1"
    assert "algo_overrides" not in meta
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "stable_reward_regression_v1"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "stable"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.15,
        "h10": 0.35,
        "h20": 0.50,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.28
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.05,
        "min_take_profit_progress_ratio": 0.45,
        "max_retrace_from_peak_ratio": 0.24,
        "bonus": 0.008,
    }
    assert reward_cfg["early_peak_decay_guard"]["penalty"] == 0.018


def test_apply_reward_candidate_pack_overrides_for_stable_short_horizon_capture() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "stable_short_horizon_capture_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_style"] == "short_horizon_capture_candidate"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.20,
        "h10": 0.50,
        "h20": 0.30,
        "h60": 0.0,
    }


def test_apply_reward_candidate_pack_overrides_for_stable_v2() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "stable_reward_regression_v2",
        "algo_overrides": {
            "ent_coef": 0.0035,
        },
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "applied"
    assert out["pack_id"] == "stable_reward_regression_v2"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.0035
    assert algo["gamma"] == 0.992
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "stable_reward_regression_v2"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "stable"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.05,
        "h10": 0.20,
        "h20": 0.65,
        "h60": 0.10,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.20
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.07,
        "min_take_profit_progress_ratio": 0.45,
        "max_retrace_from_peak_ratio": 0.22,
        "bonus": 0.012,
    }
    assert reward_cfg["early_peak_decay_guard"] == {
        "min_peak_pnl_ratio": 0.07,
        "min_drawdown_from_peak_ratio": 0.06,
        "penalty": 0.020,
    }


def test_apply_reward_candidate_pack_overrides_for_stable_future_peak_guard_off() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "stable_future_peak_guard_off_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "stable_future_peak_guard_off_candidate_v1"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.20,
        "h10": 0.50,
        "h20": 0.30,
        "h60": 0.0,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.20
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.07,
        "min_take_profit_progress_ratio": 0.45,
        "max_retrace_from_peak_ratio": 0.22,
        "bonus": 0.012,
    }
    assert reward_cfg["early_peak_decay_guard"] == {}


def test_apply_reward_candidate_pack_overrides_for_explorer_v1() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "explorer_reward_regression_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="explorer")

    assert out["status"] == "applied"
    assert out["pack_id"] == "explorer_reward_regression_v1"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.032
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "explorer_reward_regression_v1"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "explorer"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.10,
        "h10": 0.20,
        "h20": 0.35,
        "h60": 0.35,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.24
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.05,
        "min_take_profit_progress_ratio": 0.42,
        "max_retrace_from_peak_ratio": 0.28,
        "bonus": 0.010,
    }
    assert reward_cfg["false_repair_penalty"] == {
        "min_peak_pnl_ratio": 0.04,
        "decay_confirm_window": "short",
        "penalty": 0.020,
    }


def test_apply_reward_candidate_pack_overrides_explorer_v1_respects_target_trader() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "explorer_reward_regression_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "target_trader_mismatch"
    assert "algo_overrides" not in meta
    assert "reward_shaping_config" not in meta


def test_apply_reward_candidate_pack_overrides_for_explorer_v1_1() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "explorer_reward_regression_v1_1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="explorer")

    assert out["status"] == "applied"
    assert out["pack_id"] == "explorer_reward_regression_v1_1"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.032
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "explorer_reward_regression_v1_1"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "explorer"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.10,
        "h10": 0.20,
        "h20": 0.45,
        "h60": 0.25,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.18
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.05,
        "min_take_profit_progress_ratio": 0.35,
        "max_retrace_from_peak_ratio": 0.30,
        "bonus": 0.008,
    }
    assert reward_cfg["false_repair_penalty"] == {
        "min_peak_pnl_ratio": 0.07,
        "min_drawdown_from_peak_ratio": 0.08,
        "penalty": 0.010,
    }


def test_apply_reward_candidate_pack_overrides_for_explorer_v1_2() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "explorer_reward_regression_v1_2",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="explorer")

    assert out["status"] == "applied"
    assert out["pack_id"] == "explorer_reward_regression_v1_2"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.024
    assert algo["gamma"] == 0.992
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "explorer_reward_regression_v1_2"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "explorer"
    assert reward_cfg["pack_style"] == "strong_repair_confirmation"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.05,
        "h10": 0.35,
        "h20": 0.50,
        "h60": 0.10,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.24
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.06,
        "min_take_profit_progress_ratio": 0.45,
        "max_retrace_from_peak_ratio": 0.22,
        "bonus": 0.007,
    }
    assert reward_cfg["false_repair_penalty"] == {
        "min_peak_pnl_ratio": 0.05,
        "min_drawdown_from_peak_ratio": 0.05,
        "penalty": 0.018,
    }


def test_apply_reward_candidate_pack_overrides_explorer_v1_1_respects_target_trader() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "explorer_reward_regression_v1_1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "target_trader_mismatch"
    assert "algo_overrides" not in meta
    assert "reward_shaping_config" not in meta


def test_apply_reward_candidate_pack_overrides_for_trend_v1() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_reward_regression_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    assert out["pack_id"] == "trend_reward_regression_v1"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.0105
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_reward_regression_v1"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "trend"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.10,
        "h10": 0.25,
        "h20": 0.40,
        "h60": 0.25,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.30
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.05,
        "min_take_profit_progress_ratio": 0.50,
        "max_retrace_from_peak_ratio": 0.22,
        "bonus": 0.008,
    }
    assert reward_cfg["false_breakout_penalty"] == {
        "min_peak_pnl_ratio": 0.05,
        "min_drawdown_from_peak_ratio": 0.04,
        "penalty": 0.026,
    }


def test_apply_reward_candidate_pack_overrides_trend_v1_respects_target_trader() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_reward_regression_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "target_trader_mismatch"
    assert "algo_overrides" not in meta
    assert "reward_shaping_config" not in meta


def test_apply_reward_candidate_pack_overrides_for_trend_v1_1() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_reward_regression_v1_1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    assert out["pack_id"] == "trend_reward_regression_v1_1"
    algo = meta.get("algo_overrides")
    assert isinstance(algo, dict)
    assert algo["ent_coef"] == 0.0105
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_reward_regression_v1_1"
    assert reward_cfg["lane"] == "reward_candidate"
    assert reward_cfg["target_trader"] == "trend"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.05,
        "h10": 0.20,
        "h20": 0.45,
        "h60": 0.30,
    }
    assert reward_cfg["retrace_penalty_coef"] == 0.36
    assert reward_cfg["extension_gate"] == {
        "min_unrealized_pnl_ratio": 0.05,
        "min_take_profit_progress_ratio": 0.50,
        "max_retrace_from_peak_ratio": 0.18,
        "bonus": 0.008,
    }
    assert reward_cfg["false_breakout_penalty"] == {
        "min_peak_pnl_ratio": 0.05,
        "min_drawdown_from_peak_ratio": 0.03,
        "penalty": 0.034,
    }


def test_apply_reward_candidate_pack_overrides_for_trend_horizon_maturity_candidate() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_reward_horizon_maturity_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_reward_horizon_maturity_candidate_v1"
    assert (
        reward_cfg["future_horizon_maturity_mode"]
        == "strict_available_renormalized_v1"
    )
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.05,
        "h10": 0.20,
        "h20": 0.45,
        "h60": 0.30,
    }


def test_apply_reward_candidate_pack_overrides_for_trend_portfolio_exposure_candidate() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_portfolio_exposure_reward_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_portfolio_exposure_reward_candidate_v1"
    assert (
        reward_cfg["future_horizon_maturity_mode"]
        == "strict_available_renormalized_v1"
    )
    assert (
        reward_cfg["multi_horizon_return_aggregation"]
        == "portfolio_exposure_weighted_v1"
    )


def test_apply_reward_candidate_pack_overrides_for_trend_cross_sectional_excess_candidate() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_cross_sectional_excess_reward_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_cross_sectional_excess_reward_candidate_v1"
    assert (
        reward_cfg["multi_horizon_return_aggregation"]
        == "portfolio_exposure_weighted_cross_sectional_v1"
    )


def test_apply_reward_candidate_pack_overrides_trend_v1_1_respects_target_trader() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_reward_regression_v1_1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "target_trader_mismatch"
    assert "algo_overrides" not in meta
    assert "reward_shaping_config" not in meta


def test_apply_reward_candidate_pack_overrides_for_trend_continuity_candidate() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_reward_continuity_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_reward_continuity_candidate_v1"
    assert reward_cfg["nonrisk_reduce_continuity_penalty"] == {
        "coef": 0.004,
        "free_delta": 0.15,
    }


def test_apply_reward_candidate_pack_overrides_for_trend_entry_horizon_split() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "trend_entry_horizon_split_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="trend")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "trend_entry_horizon_split_candidate_v1"
    assert reward_cfg["future_horizon_maturity_mode"] == "strict_available_renormalized_v1"
    assert reward_cfg["multi_horizon_return_aggregation"] == "portfolio_exposure_weighted_v1"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.05,
        "h10": 0.20,
        "h20": 0.45,
        "h60": 0.30,
    }
    assert reward_cfg["new_entry_horizon_weights"] == {
        "h5": 0.30,
        "h10": 0.45,
        "h20": 0.25,
        "h60": 0.0,
    }


def test_apply_reward_candidate_pack_overrides_for_stable_continuity_candidate() -> None:
    meta: dict[str, object] = {
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "stable_nonrisk_reduce_continuity_candidate_v1",
    }

    out = _apply_reward_candidate_pack_overrides(meta=meta, trader_type="stable")

    assert out["status"] == "applied"
    reward_cfg = meta.get("reward_shaping_config")
    assert isinstance(reward_cfg, dict)
    assert reward_cfg["pack_id"] == "stable_nonrisk_reduce_continuity_candidate_v1"
    assert reward_cfg["multi_horizon_return_weights"] == {
        "h5": 0.20,
        "h10": 0.50,
        "h20": 0.30,
        "h60": 0.0,
    }
    assert reward_cfg["nonrisk_reduce_continuity_penalty"] == {
        "coef": 0.004,
        "free_delta": 0.15,
    }

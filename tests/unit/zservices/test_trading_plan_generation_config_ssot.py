"""
文件路径：tests/unit/zservices/test_trading_plan_generation_config_ssot.py
文件名：test_trading_plan_generation_config_ssot.py
文件职责：保护 `TradingPlanGenerationConfig` 的 SSOT 装配口径，避免新增交易计划参数继续散落或被错误解析。
"""

from __future__ import annotations


def test_trading_plan_generation_config_reads_b1_fields_from_ssot(monkeypatch) -> None:
    values = {
        "trading_plan_generation.max_position_size": 0.22,
        "trading_plan_generation.target_gross_exposure": 0.95,
        "trading_plan_generation.exposure_cap": 0.88,
        "trading_plan_generation.max_orders_per_trader": 5,
        "trading_plan_generation.max_orders_per_trader_cap": 18,
        "trading_plan_generation.max_candidate_eval_per_trader": 77,
        "trading_plan_generation.candidate_ohlcv_lookback_days": 240,
        "trading_plan_generation.enable_local_market_data_preflight": True,
        "trading_plan_generation.local_market_data_max_insufficient_history_symbols": 4,
        "trading_plan_generation.local_market_data_max_behind_symbols": 3,
        "trading_plan_generation.enable_offline_eval_weights": False,
        "trading_plan_generation.offline_eval_horizon": 90,
        "trading_plan_generation.offline_eval_max_staleness_trading_days": 11,
        "trading_plan_generation.offline_eval_carry_forward_max_staleness_trading_days": 33,
        "trading_plan_generation.trader_rl_serving_registry_path": "runtime_data/custom_trader_rl_registry.json",
        "trading_plan_generation.rl_serving_readonly_candidate_shadow_field": "ranked_symbols",
        "trading_plan_generation.market_env_weight_policy_mode": "apply",
        "trading_plan_generation.market_env_weight_policy_path": "runtime_data/custom_market_env_policy.json",
        "trading_plan_generation.market_env_weight_policy_min_samples": 8,
        "trading_plan_generation.market_env_weight_policy_clip": 0.35,
        "trading_plan_generation.market_env_weight_policy_max_window_end_lag_days": 14,
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        _try_build_trading_plan_generation_config_from_ssot,
    )

    cfg = _try_build_trading_plan_generation_config_from_ssot()

    assert float(cfg.max_position_size) == 0.22
    assert float(cfg.target_gross_exposure) == 0.95
    assert float(cfg.exposure_cap) == 0.88
    assert int(cfg.max_orders_per_trader) == 5
    assert int(cfg.max_orders_per_trader_cap) == 18
    assert int(cfg.max_candidate_eval_per_trader) == 77
    assert int(cfg.candidate_ohlcv_lookback_days) == 240
    assert cfg.enable_local_market_data_preflight is True
    assert int(cfg.local_market_data_max_insufficient_history_symbols) == 4
    assert int(cfg.local_market_data_max_behind_symbols) == 3
    assert cfg.enable_offline_eval_weights is False
    assert int(cfg.offline_eval_horizon) == 90
    assert int(cfg.offline_eval_max_staleness_trading_days) == 11
    assert int(cfg.offline_eval_carry_forward_max_staleness_trading_days) == 33
    assert str(cfg.trader_rl_serving_registry_path) == "runtime_data/custom_trader_rl_registry.json"
    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "ranked_symbols"
    assert str(cfg.market_env_weight_policy_mode) == "apply"
    assert str(cfg.market_env_weight_policy_path) == "runtime_data/custom_market_env_policy.json"
    assert int(cfg.market_env_weight_policy_min_samples) == 8
    assert float(cfg.market_env_weight_policy_clip) == 0.35
    assert int(cfg.market_env_weight_policy_max_window_end_lag_days) == 14


def test_trading_plan_generation_config_sanitizes_invalid_ssot_values(monkeypatch) -> None:
    values = {
        "trading_plan_generation.max_position_size": "-1.5",
        "trading_plan_generation.target_gross_exposure": "bad-number",
        "trading_plan_generation.exposure_cap": "-0.3",
        "trading_plan_generation.max_orders_per_trader": "-4",
        "trading_plan_generation.max_orders_per_trader_cap": "oops",
        "trading_plan_generation.max_candidate_eval_per_trader": "-9",
        "trading_plan_generation.candidate_ohlcv_lookback_days": "0",
        "trading_plan_generation.enable_local_market_data_preflight": "false",
        "trading_plan_generation.local_market_data_max_insufficient_history_symbols": "-2",
        "trading_plan_generation.local_market_data_max_behind_symbols": "bad",
        "trading_plan_generation.enable_offline_eval_weights": "off",
        "trading_plan_generation.offline_eval_horizon": "0",
        "trading_plan_generation.offline_eval_max_staleness_trading_days": "-1",
        "trading_plan_generation.offline_eval_carry_forward_max_staleness_trading_days": "bad",
        "trading_plan_generation.trader_rl_serving_registry_path": "",
        "trading_plan_generation.rl_serving_readonly_candidate_shadow_field": "weird",
        "trading_plan_generation.market_env_weight_policy_mode": "weird",
        "trading_plan_generation.market_env_weight_policy_clip": "2.0",
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        TradingPlanGenerationConfig,
        _try_build_trading_plan_generation_config_from_ssot,
    )

    default_cfg = TradingPlanGenerationConfig()
    cfg = _try_build_trading_plan_generation_config_from_ssot()

    assert float(cfg.max_position_size) == 0.0
    assert float(cfg.target_gross_exposure) == float(default_cfg.target_gross_exposure)
    assert float(cfg.exposure_cap) == 0.0
    assert int(cfg.max_orders_per_trader) == 0
    assert int(cfg.max_orders_per_trader_cap) == int(default_cfg.max_orders_per_trader_cap)
    assert int(cfg.max_candidate_eval_per_trader) == 0
    assert int(cfg.candidate_ohlcv_lookback_days) == 1
    assert cfg.enable_local_market_data_preflight is False
    assert int(cfg.local_market_data_max_insufficient_history_symbols) == 0
    assert int(cfg.local_market_data_max_behind_symbols) == int(default_cfg.local_market_data_max_behind_symbols)
    assert cfg.enable_offline_eval_weights is False
    assert int(cfg.offline_eval_horizon) == 1
    assert int(cfg.offline_eval_max_staleness_trading_days) == 0
    assert int(cfg.offline_eval_carry_forward_max_staleness_trading_days) == int(
        default_cfg.offline_eval_carry_forward_max_staleness_trading_days
    )
    assert str(cfg.trader_rl_serving_registry_path) == str(default_cfg.trader_rl_serving_registry_path)
    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "off"
    assert str(cfg.market_env_weight_policy_mode) == "shadow"
    assert float(cfg.market_env_weight_policy_clip) == 1.0


def test_trading_plan_generation_config_override_helper_inherits_ssot_base(monkeypatch) -> None:
    values = {
        "trading_plan_generation.max_position_size": 0.19,
        "trading_plan_generation.target_gross_exposure": 0.83,
        "trading_plan_generation.max_candidate_eval_per_trader": 66,
        "trading_plan_generation.candidate_ohlcv_lookback_days": 210,
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        _build_trading_plan_generation_config_with_overrides,
    )

    cfg = _build_trading_plan_generation_config_with_overrides(
        local_market_data_max_behind_symbols=10,
        market_env_weight_policy_mode="shadow",
    )

    assert float(cfg.max_position_size) == 0.19
    assert float(cfg.target_gross_exposure) == 0.83
    assert int(cfg.max_candidate_eval_per_trader) == 66
    assert int(cfg.candidate_ohlcv_lookback_days) == 210
    assert int(cfg.local_market_data_max_behind_symbols) == 10
    assert str(cfg.market_env_weight_policy_mode) == "shadow"


def test_trading_plan_generation_config_no_longer_exposes_trader_rl_mode_switch() -> None:
    import json
    from pathlib import Path

    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    cfg = TradingPlanGenerationConfig()
    config_obj = json.loads(Path("config/config.json").read_text(encoding="utf-8"))
    trading_plan_cfg = config_obj.get("trading_plan_generation") if isinstance(config_obj.get("trading_plan_generation"), dict) else {}

    assert not hasattr(cfg, "trader_rl_serving_mode")
    assert str(cfg.trader_rl_serving_registry_path) == "runtime_data/trader_rl_incumbent_registry.json"
    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "off"
    assert "trader_rl_serving_mode" not in trading_plan_cfg


def test_trading_plan_generation_config_reads_legacy_step_c_shadow_key_as_compat(monkeypatch) -> None:
    values = {
        "trading_plan_generation.rl_serving_readonly_candidate_shadow_field": None,
        "trading_plan_generation.rl_serving_selection_scores_raw_shadow_mode": "selection_scores_raw",
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        _try_build_trading_plan_generation_config_from_ssot,
    )

    cfg = _try_build_trading_plan_generation_config_from_ssot()

    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "selection_scores_raw"

"""
文件路径：tests/unit/zservices/test_trading_plan_generation_config_ssot.py
文件名：test_trading_plan_generation_config_ssot.py
文件职责：保护 `TradingPlanGenerationConfig` 的 SSOT 装配口径，避免新增交易计划参数继续散落或被错误解析。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any


def _load_generate_module_function_variants(name: str) -> list[Any]:
    path = Path("zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    variants: list[Any] = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    variants.sort(key=lambda node: int(node.lineno))
    return variants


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
        "trading_plan_generation.team_seat_budget_weight_mode": "apply",
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        try_build_trading_plan_generation_config_from_ssot,
    )

    cfg = try_build_trading_plan_generation_config_from_ssot()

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
    assert str(cfg.team_seat_budget_weight_mode) == "apply"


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
        "trading_plan_generation.h3_formal_apply_mode": "all_traders",
        "trading_plan_generation.market_env_weight_policy_mode": "weird",
        "trading_plan_generation.market_env_weight_policy_clip": "2.0",
        "trading_plan_generation.team_seat_budget_weight_mode": "bad",
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        TradingPlanGenerationConfig,
        try_build_trading_plan_generation_config_from_ssot,
    )

    default_cfg = TradingPlanGenerationConfig()
    cfg = try_build_trading_plan_generation_config_from_ssot()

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
    assert str(cfg.h3_formal_apply_mode) == "off"
    assert str(cfg.market_env_weight_policy_mode) == "shadow"
    assert float(cfg.market_env_weight_policy_clip) == 1.0
    assert str(cfg.team_seat_budget_weight_mode) == "equal"


def test_trading_plan_generation_config_accepts_guarded_h3_modes(monkeypatch) -> None:
    values = {
        "trading_plan_generation.h3_formal_apply_mode": "all_held_signals",
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        try_build_trading_plan_generation_config_from_ssot,
    )

    cfg = try_build_trading_plan_generation_config_from_ssot()

    assert str(cfg.h3_formal_apply_mode) == "all_held_signals"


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
        build_trading_plan_generation_config_with_overrides,
    )

    cfg = build_trading_plan_generation_config_with_overrides(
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


def test_trading_plan_generation_config_ssot_defaults_market_env_weight_policy_to_shadow() -> None:
    import json
    from pathlib import Path

    config_obj = json.loads(Path("config/config.json").read_text(encoding="utf-8"))
    trading_plan_cfg = config_obj.get("trading_plan_generation") if isinstance(config_obj.get("trading_plan_generation"), dict) else {}

    assert str(trading_plan_cfg.get("market_env_weight_policy_mode") or "") == "shadow"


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
        try_build_trading_plan_generation_config_from_ssot,
    )

    cfg = try_build_trading_plan_generation_config_from_ssot()

    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "selection_scores_raw"


def test_rl_serving_shadow_field_resolver_marks_legacy_compat(monkeypatch) -> None:
    values = {
        "trading_plan_generation.rl_serving_readonly_candidate_shadow_field": None,
        "trading_plan_generation.rl_serving_selection_scores_raw_shadow_mode": "selection_scores_raw",
    }

    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: values.get(path, default),
    )

    from zservices.trading.trading_plan_generation_service import (
        TradingPlanGenerationConfig,
        resolve_rl_serving_readonly_candidate_shadow_field_from_ssot,
    )

    value, diag = resolve_rl_serving_readonly_candidate_shadow_field_from_ssot(
        __import__("config.unified_config_v2", fromlist=["get_config_value"]).get_config_value,
        TradingPlanGenerationConfig(),
    )

    assert str(value) == "selection_scores_raw"
    assert diag["source"] == "ssot_legacy_compat"
    assert diag["legacy_compat_used"] is True
    assert diag["current_key_present"] is False
    assert diag["legacy_key_present"] is True


def test_trading_plan_generate_duplicate_local_config_helpers_keep_same_behavior(monkeypatch) -> None:
    get_cfg_variants = _load_generate_module_function_variants("_get_cfg")
    get_cfg2_variants = _load_generate_module_function_variants("_get_cfg2")
    unified_variants = _load_generate_module_function_variants("_get_runtime_trading_plan_generation_config")

    assert get_cfg_variants == []
    assert get_cfg2_variants == []
    assert unified_variants == []

    from zservices.trading import trading_plan_generation_shared
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_generate

    def _fake_get_config_value(key_path: str, default: Any = None) -> Any:
        values = {
            "position_sizing.mode_requested": "direct_position_mode",
            "trading_plan_generation.position_sizing.mode_requested": "prefixed_position_mode",
            "trading_plan_generation.position_sizing.apply_mode_requested": "prefixed_position_apply",
            "rebalance_scheduler.mode_requested": "direct_rebalance_mode",
            "trading_plan_generation.rebalance_scheduler.apply_mode_requested": "prefixed_rebalance_apply",
            "trading_plan_generation.rebalance_scheduler.max_trade_fraction_per_day": 0.25,
            "exit_policy.apply_mode_requested": "direct_exit_mode",
            "trading_plan_generation.exit_policy.apply_mode_requested": "prefixed_exit_mode",
            "trading_plan_generation.exit_policy.horizon_days": 21,
        }
        return values.get(str(key_path), default)

    monkeypatch.setattr("config.unified_config_v2.get_config_value", _fake_get_config_value)
    func = trading_plan_generation_service_generate._get_runtime_trading_plan_generation_config

    assert func is trading_plan_generation_shared.get_runtime_trading_plan_generation_config

    explicit_cfg = TradingPlanGenerationConfig(
        position_sizing_mode_requested_override="auto",
        position_sizing_apply_mode_requested_override="shadow",
        rebalance_scheduler_mode_requested_override="static_urgency_v1",
        rebalance_scheduler_apply_mode_requested_override="enforce",
        rebalance_scheduler_max_trade_fraction_per_day_override=0.4,
        exit_policy_apply_mode_requested_override="enforce",
        exit_policy_horizon_days_override=13,
        exit_policy_require_ack_override=False,
        exit_policy_calibration_path_override="runtime_data/custom_exit_policy.json",
    )
    assert func("position_sizing.mode_requested", "off", explicit_cfg) == "auto"
    assert func("position_sizing.apply_mode_requested", "enforce", explicit_cfg) == "shadow"
    assert func("rebalance_scheduler.mode_requested", "off", explicit_cfg) == "static_urgency_v1"
    assert func("rebalance_scheduler.apply_mode_requested", "shadow", explicit_cfg) == "enforce"
    assert func("rebalance_scheduler.max_trade_fraction_per_day", 0.5, explicit_cfg) == 0.4
    assert func("exit_policy.apply_mode_requested", "shadow", explicit_cfg) == "enforce"
    assert func("exit_policy.horizon_days", 5, explicit_cfg) == 13
    assert func("exit_policy.require_ack", True, explicit_cfg) is False
    assert func("exit_policy.calibration_path", None, explicit_cfg) == "runtime_data/custom_exit_policy.json"

    assert func("position_sizing.mode_requested", "off") == "direct_position_mode"
    assert func("position_sizing.apply_mode_requested", "enforce") == "prefixed_position_apply"
    assert func("rebalance_scheduler.mode_requested", "off") == "direct_rebalance_mode"
    assert func("rebalance_scheduler.apply_mode_requested", "shadow") == "prefixed_rebalance_apply"
    assert func("rebalance_scheduler.max_trade_fraction_per_day", 0.5) == 0.25
    assert func("position_sizing.unknown", "fallback") == "fallback"

    assert func("exit_policy.apply_mode_requested", "shadow") == "direct_exit_mode"
    assert func("exit_policy.horizon_days", 5) == 21
    assert func("exit_policy.unknown", "fallback") == "fallback"


def test_trading_plan_market_regime_position_overlay_and_static_rebalance_are_formal_defaults() -> None:
    from config.unified_config_v2 import get_config_value

    assert (
        get_config_value("trading_plan_generation.position_sizing.mode_requested")
        == "market_regime_position_overlay_v1"
    )
    assert get_config_value("trading_plan_generation.position_sizing.apply_mode_requested") == "enforce"
    assert (
        get_config_value("trading_plan_generation.rebalance_scheduler.mode_requested")
        == "static_urgency_v1"
    )
    assert get_config_value("trading_plan_generation.rebalance_scheduler.apply_mode_requested") == "enforce"
    assert get_config_value("trading_plan_generation.exit_policy.apply_mode_requested") == "enforce"
    assert get_config_value("trading_plan_generation.exit_policy.horizon_days") == 5
    assert get_config_value("trading_plan_generation.exit_policy.require_ack") is True
    assert (
        get_config_value("trading_plan_generation.exit_policy.calibration_path")
        == "runtime_data/score_return_calibration_last.json"
    )
    assert get_config_value("trading_plan_generation.h3_formal_apply_mode") == "all_held_signals"

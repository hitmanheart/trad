"""
文件路径：tests/strategies/ai_traders/test_trader_runtime_contracts.py
文件名：test_trader_runtime_contracts.py
文件职责：保护 4 个 trader 的正式轻量运行时契约，确保统一后的接口边界持续存在。
"""

from __future__ import annotations

from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.ai_traders.trader_explorer import ExplorerTrader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_runtime_base import TraderRuntimeBase
from strategies.ai_traders.trader_runtime_contracts import (
    TraderLearningFieldsRuntimeContract,
    TraderSignalRuntimeContract,
)
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TraderTrend, TrendTrader


def test_all_production_traders_implement_signal_runtime_contract() -> None:
    traders = [
        StableTrader({}),
        TraderTrend({}),
        OpportunisticTrader({}),
        ExplorerTrader({}),
    ]
    for trader in traders:
        assert isinstance(trader, TraderSignalRuntimeContract)


def test_all_production_traders_implement_learning_fields_runtime_contract() -> None:
    traders = [
        StableTrader({}),
        TraderTrend({}),
        OpportunisticTrader({}),
        ExplorerTrader({}),
    ]
    for trader in traders:
        assert isinstance(trader, TraderLearningFieldsRuntimeContract)


def test_all_production_traders_expose_same_training_entry_boundary() -> None:
    traders = [
        StableTrader({}),
        TraderTrend({}),
        OpportunisticTrader({}),
        ExplorerTrader({}),
    ]
    for trader in traders:
        assert str(getattr(trader, "training_entry_boundary", "")) == "legacy_compatibility_only"
        assert (
            str(getattr(trader, "formal_training_entrypoint", ""))
            == "zservices/training/rl_training_runtime.py"
        )


def test_all_production_traders_expose_boundary_in_status_summary() -> None:
    traders = [
        StableTrader({}),
        TraderTrend({}),
        OpportunisticTrader({}),
        ExplorerTrader({}),
    ]
    for trader in traders:
        status = trader.get_status()
        assert isinstance(status, dict)
        assert str(status.get("strategy_name", "")).strip() != ""
        assert str(status.get("trader_id", "")).strip() != ""
        assert str(status.get("version", "")).strip() != ""
        assert status["training_entry_boundary"] == "legacy_compatibility_only"
        assert (
            status["formal_training_entrypoint"]
            == "zservices/training/rl_training_runtime.py"
        )
        assert status["formal_runtime_surface"] == "signal_and_learning_fields_only"
        assert status["formal_rl_mainline_ignores_rule_knobs"] is True
        assert status["legacy_rule_knobs_runtime_tunable"] is False
        assert status["legacy_rule_knob_values_exposed"] is False
        assert status["legacy_rule_knob_status"] == "summary_only_legacy_compatibility"
        assert status["legacy_rule_internal_preset_locked"] is True
        assert "legacy_rule_knob_keys" not in status
        assert isinstance(status.get("legacy_rule_compatibility_present"), bool)
        assert isinstance(status.get("legacy_rule_compatibility_count"), int)
        assert status["trader_type"] == getattr(trader, "trader_type", "")
        assert status["seat_id"] == getattr(trader, "seat_id", "")
        assert status["primary_class_name"] == getattr(trader, "primary_class_name", "")


def test_legacy_compatibility_base_is_not_formal_runtime_unification_center() -> None:
    stable = StableTrader({})
    trend = TraderTrend({})
    opportunistic = OpportunisticTrader({})
    explorer = ExplorerTrader({})

    assert not isinstance(stable, BaseEnvTrader)
    assert not isinstance(trend, BaseEnvTrader)
    assert not isinstance(opportunistic, BaseEnvTrader)
    assert not isinstance(explorer, BaseEnvTrader)

    assert stable.get_status()["compatibility_role"] == "contract_runtime_only"
    assert trend.get_status()["compatibility_role"] == "contract_runtime_only"
    assert opportunistic.get_status()["compatibility_role"] == "contract_runtime_only"
    assert explorer.get_status()["compatibility_role"] == "contract_runtime_only"

    assert stable.get_status()["legacy_training_shell_present"] is False
    assert trend.get_status()["legacy_training_shell_present"] is False
    assert opportunistic.get_status()["legacy_training_shell_present"] is False
    assert explorer.get_status()["legacy_training_shell_present"] is False
    assert stable.get_status()["legacy_prediction_shell_present"] is False
    assert trend.get_status()["legacy_prediction_shell_present"] is False
    assert opportunistic.get_status()["legacy_prediction_shell_present"] is False
    assert explorer.get_status()["legacy_prediction_shell_present"] is False
    assert stable.get_status()["legacy_prediction_entrypoint"] == "none"
    assert trend.get_status()["legacy_prediction_entrypoint"] == "none"
    assert opportunistic.get_status()["legacy_prediction_entrypoint"] == "none"
    assert explorer.get_status()["legacy_prediction_entrypoint"] == "none"


def test_stable_no_longer_exposes_legacy_training_shell_methods() -> None:
    trader = StableTrader({})

    assert not hasattr(trader, "prepare_data")
    assert not hasattr(trader, "create_environment")
    assert not hasattr(trader, "train_model")
    assert not hasattr(trader, "predict_action")
    assert not hasattr(trader, "generate_trading_signals")
    assert not hasattr(trader, "predict")
    assert not hasattr(trader, "save_model")
    assert not hasattr(trader, "load_model")


def test_trend_trader_is_primary_class_name_and_old_name_is_alias() -> None:
    assert TrendTrader.__name__ == "TrendTrader"
    assert TraderTrend is TrendTrader


def test_all_production_traders_share_same_runtime_base_core_methods() -> None:
    trader_cases = [
        (StableTrader, "stable", "StableTrader"),
        (TrendTrader, "trend", "TrendTrader"),
        (OpportunisticTrader, "opportunistic", "OpportunisticTrader"),
        (ExplorerTrader, "explorer", "ExplorerTrader"),
    ]

    for trader_cls, trader_type, primary_class_name in trader_cases:
        trader = trader_cls({})
        assert issubclass(trader_cls, TraderRuntimeBase)
        assert trader_cls.generate_learning_fields is TraderRuntimeBase.generate_learning_fields
        assert trader_cls._extract_seat_state is TraderRuntimeBase._extract_seat_state
        assert trader_cls._resolve_learning_fields_candidate is TraderRuntimeBase._resolve_learning_fields_candidate
        assert trader_cls._extract_symbol_from_ohlcv is TraderRuntimeBase._extract_symbol_from_ohlcv
        assert trader_cls._apply_buy_side_signal is TraderRuntimeBase._apply_buy_side_signal
        assert trader_cls._attach_seat_state_features is TraderRuntimeBase._attach_seat_state_features
        assert trader_cls._current_position_ratio is TraderRuntimeBase._current_position_ratio
        assert trader_cls._extract_current_symbol_position is TraderRuntimeBase._extract_current_symbol_position
        assert trader_cls._has_current_position is TraderRuntimeBase._has_current_position
        assert trader_cls._build_held_position_context is TraderRuntimeBase._build_held_position_context
        assert trader_cls._build_seat_budget_snapshot is TraderRuntimeBase._build_seat_budget_snapshot
        assert trader_cls._extract_experiment_flags is TraderRuntimeBase._extract_experiment_flags
        assert trader_cls._experiment_enabled is TraderRuntimeBase._experiment_enabled
        assert trader_cls._build_held_add_budget_context is TraderRuntimeBase._build_held_add_budget_context
        assert trader_cls._cap_held_add_target is TraderRuntimeBase._cap_held_add_target
        assert trader_cls._has_held_add_budget is TraderRuntimeBase._has_held_add_budget
        assert trader_cls._min_increment_satisfied is TraderRuntimeBase._min_increment_satisfied
        assert trader_cls._build_reasoning_text is TraderRuntimeBase._build_reasoning_text
        assert trader_cls._build_held_reasoning_snapshot is TraderRuntimeBase._build_held_reasoning_snapshot
        assert trader_cls._build_reasoning_text_from_snapshot is TraderRuntimeBase._build_reasoning_text_from_snapshot
        assert trader_cls._build_held_reasoning is TraderRuntimeBase._build_held_reasoning
        assert trader_cls._build_held_reduce_signal is TraderRuntimeBase._build_held_reduce_signal
        assert trader_cls._build_held_exit_signal is TraderRuntimeBase._build_held_exit_signal
        assert trader_cls._build_held_keep_signal is TraderRuntimeBase._build_held_keep_signal
        assert trader_cls._build_held_add_signal is TraderRuntimeBase._build_held_add_signal
        assert getattr(trader_cls, "TRADER_TYPE", "") == trader_type
        assert getattr(trader_cls, "SEAT_ID", "") == trader_type
        assert getattr(trader_cls, "PRIMARY_CLASS_NAME", "") == primary_class_name
        assert trader.trader_type == trader_type
        assert trader.seat_id == trader_type
        assert trader.primary_class_name == primary_class_name


def test_formal_runtime_status_no_longer_exposes_rule_knob_values() -> None:
    trend = TrendTrader({})
    opportunistic = OpportunisticTrader({})
    explorer = ExplorerTrader({})

    trend_status = trend.get_status()
    opportunistic_status = opportunistic.get_status()
    explorer_status = explorer.get_status()

    for status in (trend_status, opportunistic_status, explorer_status):
        assert "position_size" not in status
        assert "trend_window" not in status
        assert "momentum_threshold" not in status
        assert "buy_threshold" not in status
        assert "legacy_rule_knob_keys" not in status
        assert "legacy_rule_knob_source" not in status
        assert status["legacy_rule_compatibility_present"] is True

    assert trend_status["legacy_rule_compatibility_count"] == 3
    assert opportunistic_status["legacy_rule_compatibility_count"] == 1
    assert explorer_status["legacy_rule_compatibility_count"] == 5


def test_legacy_rule_key_name_list_is_fully_retired_from_runtime_surface() -> None:
    trend = TrendTrader({})
    opportunistic = OpportunisticTrader({})
    explorer = ExplorerTrader({})

    for trader in (trend, opportunistic, explorer):
        status = trader.get_status()
        assert "legacy_rule_knob_keys" not in status
        assert not hasattr(trader.__class__, "LEGACY_RULE_KNOB_KEYS")


def test_compatibility_rule_knobs_are_locked_to_internal_presets() -> None:
    trend = TrendTrader({"trend_window": 99, "momentum_threshold": 0.99, "position_size": 0.99})
    stable = StableTrader({"position_size": 0.99})
    opportunistic = OpportunisticTrader({"position_size": 0.99})
    explorer = ExplorerTrader(
        {
            "position_size": 0.99,
            "short_window": 99,
            "mid_window": 199,
            "long_window": 299,
            "volume_window": 88,
            "buy_threshold": 0.99,
        }
    )

    assert trend.trend_window == 20
    assert abs(float(trend.momentum_threshold) - 0.02) < 1e-12
    assert abs(float(trend.position_size) - 0.15) < 1e-12
    assert abs(float(stable.COMPAT_POSITION_SIZE) - 0.08) < 1e-12
    assert abs(float(opportunistic.position_size) - 0.10) < 1e-12
    assert abs(float(explorer.position_size) - 0.12) < 1e-12
    assert explorer.short_window == 5
    assert explorer.mid_window == 20
    assert explorer.long_window == 60
    assert explorer.volume_window == 20
    assert abs(float(explorer.buy_threshold) - 0.03) < 1e-12


def test_opportunistic_and_explorer_no_longer_expose_legacy_signal_alias() -> None:
    assert not hasattr(OpportunisticTrader({}), "generate_trading_signals")
    assert not hasattr(ExplorerTrader({}), "generate_trading_signals")


def test_opportunistic_no_longer_exposes_legacy_training_shell_methods() -> None:
    trader = OpportunisticTrader({})
    assert not hasattr(trader, "train")
    assert not hasattr(trader, "predict")
    assert not hasattr(trader, "evaluate")
    assert not hasattr(trader, "save_model")
    assert not hasattr(trader, "load_model")
    assert not hasattr(trader, "training_engine")


def test_explorer_no_longer_exposes_legacy_training_shell_methods() -> None:
    trader = ExplorerTrader({})
    assert not hasattr(trader, "prepare_data")
    assert not hasattr(trader, "create_environment")
    assert not hasattr(trader, "train_model")

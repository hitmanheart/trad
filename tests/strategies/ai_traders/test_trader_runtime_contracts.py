"""
文件路径：tests/strategies/ai_traders/test_trader_runtime_contracts.py
文件名：test_trader_runtime_contracts.py
文件职责：保护 4 个 trader 的正式轻量运行时契约，确保统一后的接口边界持续存在。
"""

from __future__ import annotations

from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.ai_traders.trader_explorer import ExplorerTrader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_runtime_contracts import (
    TraderLearningFieldsRuntimeContract,
    TraderSignalRuntimeContract,
)
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TraderTrend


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


def test_legacy_compatibility_base_is_not_formal_runtime_unification_center() -> None:
    stable = StableTrader({})
    trend = TraderTrend({})
    opportunistic = OpportunisticTrader({})
    explorer = ExplorerTrader({})

    assert isinstance(stable, BaseEnvTrader)
    assert not isinstance(trend, BaseEnvTrader)
    assert not isinstance(opportunistic, BaseEnvTrader)
    assert not isinstance(explorer, BaseEnvTrader)

    assert stable.get_status()["compatibility_role"] == "legacy_compatibility_base"
    assert trend.get_status()["compatibility_role"] == "contract_runtime_only"
    assert opportunistic.get_status()["compatibility_role"] == "contract_runtime_only"
    assert explorer.get_status()["compatibility_role"] == "contract_runtime_only"

    assert stable.get_status()["legacy_training_shell_present"] is False
    assert trend.get_status()["legacy_training_shell_present"] is False
    assert opportunistic.get_status()["legacy_training_shell_present"] is False
    assert explorer.get_status()["legacy_training_shell_present"] is False
    assert stable.get_status()["legacy_prediction_shell_present"] is True
    assert trend.get_status()["legacy_prediction_shell_present"] is False
    assert opportunistic.get_status()["legacy_prediction_shell_present"] is False
    assert explorer.get_status()["legacy_prediction_shell_present"] is False
    assert stable.get_status()["legacy_prediction_entrypoint"] == "predict_action_compat_only"
    assert trend.get_status()["legacy_prediction_entrypoint"] == "none"
    assert opportunistic.get_status()["legacy_prediction_entrypoint"] == "none"
    assert explorer.get_status()["legacy_prediction_entrypoint"] == "none"


def test_stable_no_longer_exposes_legacy_training_shell_methods() -> None:
    trader = StableTrader({})

    assert not hasattr(trader, "prepare_data")
    assert not hasattr(trader, "create_environment")
    assert not hasattr(trader, "train_model")
    assert hasattr(trader, "predict_action")
    assert not hasattr(trader, "generate_trading_signals")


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

"""
文件路径：tests/strategies/ai_traders/test_trader_runtime_contracts.py
文件名：test_trader_runtime_contracts.py
文件职责：保护 4 个 trader 的正式轻量运行时契约，确保统一后的接口边界持续存在。
"""

from __future__ import annotations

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

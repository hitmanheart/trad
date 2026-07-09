"""
文件路径：tests/strategies/ai_traders/test_trader_signal_context_contract.py
文件名：test_trader_signal_context_contract.py
文件职责：保护 4 个 trader 的统一核心方法契约，确保都能接受同一套 portfolio_context 输入，并明确 4 个 trader 都已进入统一最小 held 语义；其中 stable 允许直接 held_add，explorer 的 held_add 仍受实验边界约束。
"""

from __future__ import annotations

import inspect
from typing import Protocol, get_type_hints

import pandas as pd

from strategies.ai_traders.trader_explorer import ExplorerTrader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_runtime_support import (
    TraderLearningFieldsPayload,
    TraderSignalPayload,
    TraderTechnicalFeatureSnapshot,
)
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader


class _SignalTrader(Protocol):
    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: object) -> TraderSignalPayload: ...

    def generate_learning_fields(
        self,
        ohlcv: pd.DataFrame,
        prediction: dict[str, object] | None = None,
        portfolio_context: dict[str, object] | None = None,
    ) -> TraderLearningFieldsPayload: ...


def _make_basic_ohlcv(n: int = 40) -> pd.DataFrame:
    rows = []
    base = 10.0
    for idx in range(n):
        close = base + idx * 0.05
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": close - 0.02,
                "high": close + 0.03,
                "low": close - 0.03,
                "close": close,
                "volume": 1_000_000 + idx * 500,
            }
        )
    return pd.DataFrame(rows)


def test_all_traders_use_same_generate_signals_first_parameter_name() -> None:
    traders: list[_SignalTrader] = [
        StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        TrendTrader({"position_size": 0.15}),
        OpportunisticTrader({"position_size": 0.10}),
        ExplorerTrader({"position_size": 0.12}),
    ]

    for trader in traders:
        params = list(inspect.signature(trader.generate_signals).parameters.values())
        assert params
        assert params[0].name == "ohlcv"


def test_all_traders_use_same_generate_learning_fields_signature() -> None:
    traders: list[_SignalTrader] = [
        StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        TrendTrader({"position_size": 0.15}),
        OpportunisticTrader({"position_size": 0.10}),
        ExplorerTrader({"position_size": 0.12}),
    ]

    for trader in traders:
        params = list(inspect.signature(trader.generate_learning_fields).parameters.values())
        assert [param.name for param in params] == ["ohlcv", "prediction", "portfolio_context"]


def test_learning_fields_payload_uses_typed_technical_snapshot() -> None:
    hints = get_type_hints(TraderLearningFieldsPayload)
    assert hints["technical_feature_snapshot"] is TraderTechnicalFeatureSnapshot


def test_all_traders_accept_same_portfolio_context_keyword() -> None:
    ohlcv = _make_basic_ohlcv()
    portfolio_context = {
        "seat_state_snapshot": {
            "seats": {
                "stable": {"status": "active", "approved_buying_power": 10_000.0},
                "trend": {"status": "active", "approved_buying_power": 10_000.0},
                "opportunistic": {"status": "active", "approved_buying_power": 10_000.0},
                "explorer": {"status": "active", "approved_buying_power": 10_000.0},
            }
        }
    }
    traders: list[_SignalTrader] = [
        StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        TrendTrader({"position_size": 0.15}),
        OpportunisticTrader({"position_size": 0.10}),
        ExplorerTrader({"position_size": 0.12}),
    ]

    for trader in traders:
        out = trader.generate_signals(ohlcv, portfolio_context=portfolio_context)
        assert isinstance(out, dict)
        assert str(out.get("action") or "hold") in {"buy", "hold", "sell"}
        assert float(out.get("position", 0.0) or 0.0) >= 0.0


def test_all_traders_accept_current_symbol_position_context() -> None:
    ohlcv = _make_basic_ohlcv()
    portfolio_context = {
        "seat_state_snapshot": {
            "seats": {
                "stable": {"status": "active", "approved_buying_power": 10_000.0},
                "trend": {"status": "active", "approved_buying_power": 10_000.0},
                "opportunistic": {"status": "active", "approved_buying_power": 10_000.0},
                "explorer": {"status": "active", "approved_buying_power": 10_000.0},
            }
        },
        "current_symbol_position": {
            "symbol": "000001.SZ",
            "owner_trader": "stable",
            "seat_id": "stable",
            "shares_total": 1_000.0,
            "sellable_shares": 1_000.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.0,
            "has_position": True,
        },
    }
    traders: list[_SignalTrader] = [
        StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        TrendTrader({"position_size": 0.15}),
        OpportunisticTrader({"position_size": 0.10}),
        ExplorerTrader({"position_size": 0.12}),
    ]

    for trader in traders:
        out = trader.generate_signals(ohlcv, portfolio_context=portfolio_context)
        assert isinstance(out, dict)
        assert str(out.get("action") or "hold") in {"buy", "hold", "sell"}
        assert float(out.get("position", 0.0) or 0.0) >= 0.0


def test_explorer_switches_to_held_semantics_when_current_symbol_position_is_present() -> None:
    ohlcv = _make_basic_ohlcv()
    base_context = {
        "seat_state_snapshot": {
            "seats": {
                "explorer": {"status": "active", "approved_buying_power": 10_000.0},
            }
        }
    }
    pos_context = {
        **base_context,
        "current_symbol_position": {
            "symbol": "000001.SZ",
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "shares_total": 1_000.0,
            "sellable_shares": 1_000.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.0,
            "has_position": True,
        },
    }
    trader = ExplorerTrader({"position_size": 0.12})

    out_base = trader.generate_signals(ohlcv, portfolio_context=base_context)
    out_pos = trader.generate_signals(ohlcv, portfolio_context=pos_context)
    assert isinstance(out_base, dict)
    assert isinstance(out_pos, dict)
    assert str(out_base.get("action") or "hold") == "hold"
    assert str(out_pos.get("seat_action_mode") or "") in {"held_keep", "held_reduce", "held_exit"}
    assert "held_" in str(out_pos.get("reasoning") or "")
    raw_snapshot = out_pos.get("held_reasoning_snapshot")
    snapshot = raw_snapshot if isinstance(raw_snapshot, dict) else {}
    assert str(snapshot.get("reasoning_key") or "").startswith("held_")

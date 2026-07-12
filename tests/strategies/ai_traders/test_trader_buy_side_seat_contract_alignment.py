"""
文件路径：tests/strategies/ai_traders/test_trader_buy_side_seat_contract_alignment.py
文件名：test_trader_buy_side_seat_contract_alignment.py
文件职责：保护 4 个 trader 在买入侧统一消费席位预算快照，避免 frozen/limited/active 三种最小语义再次各写各的。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import pandas as pd
import pytest

from strategies.ai_traders.trader_explorer import ExplorerTrader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_runtime_contracts import TraderSignalPayload
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader


class _SignalTrader(Protocol):
    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: object) -> TraderSignalPayload: ...


TraderFactory = Callable[[], _SignalTrader]
DataFactory = Callable[[], pd.DataFrame]


def _require_float(value: object) -> float:
    assert isinstance(value, str | int | float)
    return float(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _make_trending_rows(step: float = 0.05, n: int = 60) -> pd.DataFrame:
    rows = []
    base = 10.0
    for idx in range(n):
        close = base + idx * step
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


def _make_explorer_buy_rows() -> pd.DataFrame:
    rows = []
    base = 10.0
    for idx in range(60):
        close = base + idx * 0.08
        volume = 1_000_000 if idx < 55 else 1_500_000
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": close - 0.02,
                "high": close + 0.03,
                "low": close - 0.03,
                "close": close,
                "volume": volume,
            }
        )
    return pd.DataFrame(rows)


def _seat_context(
    trader: str,
    *,
    status: str,
    approved_buying_power: float,
    deployable_cash: float = 5_000.0,
    reserved_cash: float = 10_000.0,
    committed_capital: float = 85_000.0,
    constraints_applied: list[str] | None = None,
) -> dict[str, object]:
    return {
        "seat_state_snapshot": {
            "seats": {
                trader: {
                    "status": status,
                    "approved_buying_power": approved_buying_power,
                    "deployable_cash": deployable_cash,
                    "reserved_cash": reserved_cash,
                    "committed_capital": committed_capital,
                    "constraints_applied": list(constraints_applied or []),
                    "positions_summary": {"sellable_symbol_count": 1, "locked_symbol_count": 0},
                }
            }
        }
    }


@pytest.mark.parametrize(
    ("trader_name", "factory", "data_factory"),
    [
        ("stable", lambda: StableTrader({"enable_news_policy_features": False, "position_size": 0.08}), _make_trending_rows),
        ("trend", lambda: TrendTrader({"position_size": 0.15}), _make_trending_rows),
        ("opportunistic", lambda: OpportunisticTrader({"position_size": 0.10}), _make_trending_rows),
        ("explorer", lambda: ExplorerTrader({"position_size": 0.12}), _make_explorer_buy_rows),
    ],
)
def test_buy_side_traders_block_buy_when_seat_frozen(
    trader_name: str,
    factory: TraderFactory,
    data_factory: DataFactory,
) -> None:
    trader = factory()
    out = trader.generate_signals(
        data_factory(),
        portfolio_context=_seat_context(
            trader_name,
            status="frozen",
            approved_buying_power=0.0,
            deployable_cash=0.0,
            reserved_cash=5_000.0,
            committed_capital=95_000.0,
            constraints_applied=["no_owned_signals_today"],
        ),
    )

    assert str(out.get("action") or "") == "hold"
    assert float(out.get("position") or 0.0) == 0.0
    assert float(out.get("confidence") or 0.0) == 0.0
    assert bool(out.get("seat_state_applied")) is True
    assert str(out.get("seat_action_mode") or "") == "blocked"
    assert float(out.get("approved_buying_power") or 0.0) == 0.0
    raw_features = out.get("seat_state_features")
    features = raw_features if isinstance(raw_features, dict) else {}
    assert _require_float(features["reserved_cash_ratio"]) >= 0.0
    assert _require_float(features["approved_buying_power_ratio"]) == 0.0
    assert "seat_blocked(" in str(out.get("reasoning") or "")


@pytest.mark.parametrize(
    ("trader_name", "factory", "data_factory"),
    [
        ("stable", lambda: StableTrader({"enable_news_policy_features": False, "position_size": 0.08}), _make_trending_rows),
        ("trend", lambda: TrendTrader({"position_size": 0.15}), _make_trending_rows),
        ("opportunistic", lambda: OpportunisticTrader({"position_size": 0.10}), _make_trending_rows),
        ("explorer", lambda: ExplorerTrader({"position_size": 0.12}), _make_explorer_buy_rows),
    ],
)
def test_buy_side_traders_mark_active_buy_when_seat_is_open(
    trader_name: str,
    factory: TraderFactory,
    data_factory: DataFactory,
) -> None:
    trader = factory()
    out = trader.generate_signals(
        data_factory(),
        portfolio_context=_seat_context(
            trader_name,
            status="active",
            approved_buying_power=100_000.0,
            deployable_cash=100_000.0,
            reserved_cash=0.0,
            committed_capital=0.0,
        ),
    )

    assert str(out.get("action") or "") == "buy"
    assert float(out.get("position") or 0.0) > 0.0
    assert bool(out.get("seat_state_applied")) is True
    assert str(out.get("seat_action_mode") or "") == "active_buy"
    assert float(out.get("approved_buying_power") or 0.0) == 100_000.0
    raw_features = out.get("seat_state_features")
    features = raw_features if isinstance(raw_features, dict) else {}
    assert _require_float(features["deployable_cash_ratio"]) > 0.0
    assert _require_float(features["approved_buying_power_ratio"]) > 0.0
    assert "seat_state(" in str(out.get("reasoning") or "")
    assert str(out.get("source") or "") == f"{trader_name}.generate_signals"


@pytest.mark.parametrize(
    ("trader_name", "factory", "data_factory"),
    [
        ("stable", lambda: StableTrader({"enable_news_policy_features": False, "position_size": 0.08}), _make_trending_rows),
        ("trend", lambda: TrendTrader({"position_size": 0.15}), _make_trending_rows),
        ("opportunistic", lambda: OpportunisticTrader({"position_size": 0.10}), _make_trending_rows),
        ("explorer", lambda: ExplorerTrader({"position_size": 0.12}), _make_explorer_buy_rows),
    ],
)
def test_buy_side_traders_cap_position_when_seat_limited(
    trader_name: str,
    factory: TraderFactory,
    data_factory: DataFactory,
) -> None:
    trader = factory()
    baseline = trader.generate_signals(
        data_factory(),
        portfolio_context=_seat_context(trader_name, status="active", approved_buying_power=10_000.0),
    )
    limited = trader.generate_signals(
        data_factory(),
        portfolio_context=_seat_context(
            trader_name,
            status="limited",
            approved_buying_power=2_000.0,
            deployable_cash=5_000.0,
            reserved_cash=10_000.0,
            committed_capital=85_000.0,
            constraints_applied=["industry_crowding"],
        ),
    )

    assert str(baseline.get("action") or "") == "buy"
    assert str(limited.get("action") or "") == "buy"
    assert 0.0 < float(limited.get("position") or 0.0) < float(baseline.get("position") or 0.0)
    assert bool(limited.get("seat_state_applied")) is True
    assert str(limited.get("seat_action_mode") or "") == "limited_buy"
    assert float(limited.get("approved_buying_power") or 0.0) == 2_000.0
    raw_features = limited.get("seat_state_features")
    features = raw_features if isinstance(raw_features, dict) else {}
    assert _require_float(features["deployable_cash_ratio"]) > 0.0
    assert _require_float(features["approved_buying_power_ratio"]) > 0.0
    assert _require_int(features["symbol_count"]) >= 0
    assert "seat_state(" in str(limited.get("reasoning") or "")

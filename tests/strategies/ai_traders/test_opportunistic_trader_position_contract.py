"""
文件路径：tests/strategies/ai_traders/test_opportunistic_trader_position_contract.py
文件名：test_opportunistic_trader_position_contract.py
文件职责：保护 Phase C2 第二刀中 OpportunisticTrader 的最小持仓后卖出语义，确保已持仓机会票能区分 held_keep / held_reduce / held_exit。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from strategies.ai_traders.trader_opportunistic import OpportunisticTrader


def _make_rows(close_values: list[float]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for idx, price in enumerate(close_values):
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": price + 0.01,
                "high": price + 0.03,
                "low": price - 0.03,
                "close": price,
                "volume": 1_000_000 + idx * 500,
            }
        )
    return pd.DataFrame(rows)


def _opportunistic_context() -> dict[str, Any]:
    return {
        "seat_state_snapshot": {
            "seats": {
                "opportunistic": {
                    "status": "active",
                    "approved_buying_power": 8_000.0,
                    "deployable_cash": 20_000.0,
                    "reserved_cash": 10_000.0,
                    "committed_capital": 70_000.0,
                }
            }
        },
        "current_symbol_position": {
            "symbol": "000001.SZ",
            "owner_trader": "opportunistic",
            "seat_id": "opportunistic",
            "shares_total": 600.0,
            "sellable_shares": 600.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.2,
            "has_position": True,
        },
    }


def test_opportunistic_trader_marks_held_keep_for_owned_position_when_price_keeps_rising() -> None:
    trader = OpportunisticTrader({"position_size": 0.10})
    close = [10.0 + idx * 0.05 for idx in range(40)]
    out = trader.generate_signals(_make_rows(close), portfolio_context=_opportunistic_context())

    assert out["action"] == "hold"
    assert float(out["position"]) == 0.0
    assert str(out.get("seat_action_mode") or "") == "held_keep"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_keep_minimal" in str(out.get("reasoning") or "")


def test_opportunistic_trader_emits_minimal_reduce_for_owned_position_when_price_softens() -> None:
    trader = OpportunisticTrader({"position_size": 0.10})
    close = [10.0 + idx * 0.05 for idx in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49]
    out = trader.generate_signals(_make_rows(close), portfolio_context=_opportunistic_context())

    assert out["action"] == "sell"
    assert 0.0 < float(out["position"]) < 0.2
    assert str(out.get("seat_action_mode") or "") == "held_reduce"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_reduce_minimal" in str(out.get("reasoning") or "")


def test_opportunistic_trader_emits_minimal_exit_for_owned_position_when_price_breaks_fast() -> None:
    trader = OpportunisticTrader({"position_size": 0.10})
    close = [10.0 + idx * 0.05 for idx in range(35)] + [11.70, 11.20, 10.80, 10.40, 10.10]
    out = trader.generate_signals(_make_rows(close), portfolio_context=_opportunistic_context())

    assert out["action"] == "sell"
    assert float(out["position"]) == 0.0
    assert float(out["confidence"]) > 0.0
    assert str(out.get("seat_action_mode") or "") == "held_exit"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_exit_minimal" in str(out.get("reasoning") or "")

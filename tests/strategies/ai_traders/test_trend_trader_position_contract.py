"""
文件路径：tests/strategies/ai_traders/test_trend_trader_position_contract.py
文件名：test_trend_trader_position_contract.py
文件职责：保护 Phase C2 当前 TrendTrader 的最小持仓语义，确保已持仓股票能区分 held_add / held_reduce / held_exit，避免旧的 held_keep 预期继续误导主链。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from strategies.ai_traders.trader_trend import TrendTrader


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


def _trend_context() -> dict[str, Any]:
    return {
        "seat_state_snapshot": {
            "seats": {
                "trend": {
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
            "owner_trader": "trend",
            "seat_id": "trend",
            "shares_total": 600.0,
            "sellable_shares": 600.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.2,
            "has_position": True,
        },
    }


def test_trend_trader_emits_minimal_held_add_for_owned_position_when_trend_remains_strong() -> None:
    trader = TrendTrader({"position_size": 0.15})
    close = [10.0 + idx * 0.05 for idx in range(40)]
    out = trader.generate_signals(_make_rows(close), portfolio_context=_trend_context())

    assert out["action"] == "buy"
    assert float(out["position"]) > 0.0
    assert str(out.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}
    assert bool(out.get("seat_state_applied")) is True
    assert "held_add_minimal" in str(out.get("reasoning") or "")


def test_trend_trader_emits_minimal_reduce_for_owned_position_when_trend_softens() -> None:
    trader = TrendTrader({"position_size": 0.15})
    close = [10.0 + idx * 0.04 for idx in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]
    out = trader.generate_signals(_make_rows(close), portfolio_context=_trend_context())

    assert out["action"] == "sell"
    assert 0.0 < float(out["position"]) < 0.2
    assert str(out.get("seat_action_mode") or "") == "held_reduce"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_reduce_minimal" in str(out.get("reasoning") or "")


def test_trend_trader_emits_minimal_exit_for_owned_position_when_trend_breaks() -> None:
    trader = TrendTrader({"position_size": 0.15})
    close = [10.0 + idx * 0.05 for idx in range(30)] + [11.0, 10.7, 10.3, 10.0, 9.8, 9.6, 9.4, 9.2, 9.1, 9.0]
    out = trader.generate_signals(_make_rows(close), portfolio_context=_trend_context())

    assert out["action"] == "sell"
    assert float(out["position"]) == 0.0
    assert float(out["confidence"]) > 0.0
    assert str(out.get("seat_action_mode") or "") == "held_exit"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_exit_minimal" in str(out.get("reasoning") or "")

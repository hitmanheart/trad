"""
文件路径：tests/strategies/ai_traders/test_trader_held_position_contract_alignment.py
文件名：test_trader_held_position_contract_alignment.py
文件职责：保护 stable / trend / opportunistic / explorer 四个已进入最小持仓语义的 trader，在 held_add / held_keep / held_reduce / held_exit 上继续输出统一核心字段，避免后续各改各的导致脑裂。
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


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _make_rows(close_values: list[float], *, open_offset: float = 0.01, high_offset: float = 0.03, low_offset: float = 0.03) -> pd.DataFrame:
    rows = []
    for idx, price in enumerate(close_values):
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": price + open_offset,
                "high": price + high_offset,
                "low": price - low_offset,
                "close": price,
                "volume": 1_000_000 + idx * 500,
            }
        )
    return pd.DataFrame(rows)


def _stable_context() -> dict[str, object]:
    return {
        "seat_state_snapshot": {
            "seats": {
                "stable": {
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
            "owner_trader": "stable",
            "seat_id": "stable",
            "shares_total": 600.0,
            "sellable_shares": 600.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.2,
            "has_position": True,
        },
    }


def _trend_context() -> dict[str, object]:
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


def _opportunistic_context() -> dict[str, object]:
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


def _explorer_context() -> dict[str, object]:
    return {
        "seat_state_snapshot": {
            "seats": {
                "explorer": {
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
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "shares_total": 600.0,
            "sellable_shares": 600.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.2,
            "has_position": True,
        },
    }




CASE_TABLE = [
    (
        "stable_keep",
        lambda: StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        _stable_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(40)], open_offset=0.02, high_offset=0.05, low_offset=0.05),
        "held_keep",
        "hold",
        lambda v: float(v) == 0.0,
    ),
    (
        "stable_reduce",
        lambda: StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        _stable_context,
        _make_rows([10.0 + idx * 0.04 for idx in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]),
        "held_reduce",
        "sell",
        lambda v: 0.0 < float(v) < 0.2,
    ),
    (
        "stable_exit",
        lambda: StableTrader({"enable_news_policy_features": False, "position_size": 0.08}),
        _stable_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(30)] + [11.0, 10.7, 10.3, 10.0, 9.8, 9.6, 9.4, 9.2, 9.1, 9.0], open_offset=0.02, high_offset=0.05, low_offset=0.05),
        "held_exit",
        "sell",
        lambda v: float(v) == 0.0,
    ),
    (
        "trend_add",
        lambda: TrendTrader({"position_size": 0.15}),
        _trend_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(40)]),
        "active_buy",
        "buy",
        lambda v: float(v) > 0.0,
    ),
    (
        "trend_reduce",
        lambda: TrendTrader({"position_size": 0.15}),
        _trend_context,
        _make_rows([10.0 + idx * 0.04 for idx in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]),
        "held_reduce",
        "sell",
        lambda v: 0.0 < float(v) < 0.2,
    ),
    (
        "trend_exit",
        lambda: TrendTrader({"position_size": 0.15}),
        _trend_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(30)] + [11.0, 10.7, 10.3, 10.0, 9.8, 9.6, 9.4, 9.2, 9.1, 9.0]),
        "held_exit",
        "sell",
        lambda v: float(v) == 0.0,
    ),
    (
        "opportunistic_keep",
        lambda: OpportunisticTrader({"position_size": 0.10}),
        _opportunistic_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(40)]),
        "held_keep",
        "hold",
        lambda v: float(v) == 0.0,
    ),
    (
        "opportunistic_reduce",
        lambda: OpportunisticTrader({"position_size": 0.10}),
        _opportunistic_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49]),
        "held_reduce",
        "sell",
        lambda v: 0.0 < float(v) < 0.2,
    ),
    (
        "opportunistic_exit",
        lambda: OpportunisticTrader({"position_size": 0.10}),
        _opportunistic_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(35)] + [11.70, 11.20, 10.80, 10.40, 10.10]),
        "held_exit",
        "sell",
        lambda v: float(v) == 0.0,
    ),
    (
        "explorer_keep",
        lambda: ExplorerTrader({"position_size": 0.12}),
        _explorer_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(35)] + [11.96, 12.05, 12.14, 12.24, 12.35]),
        "held_keep",
        "hold",
        lambda v: float(v) == 0.0,
    ),
    (
        "explorer_reduce",
        lambda: ExplorerTrader({"position_size": 0.12}),
        _explorer_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(34)] + [11.74, 11.72, 11.70, 11.69, 11.68, 11.69]),
        "held_reduce",
        "sell",
        lambda v: 0.0 < float(v) < 0.2,
    ),
    (
        "explorer_exit",
        lambda: ExplorerTrader({"position_size": 0.12}),
        _explorer_context,
        _make_rows([10.0 + idx * 0.05 for idx in range(34)] + [11.62, 11.45, 11.20, 10.95, 10.78, 10.60]),
        "held_exit",
        "sell",
        lambda v: float(v) == 0.0,
    ),
]


@pytest.mark.parametrize(
    "case_name,trader_factory,context_factory,ohlcv,expected_mode,expected_action,position_check",
    CASE_TABLE,
    ids=[row[0] for row in CASE_TABLE],
)
def test_held_position_traders_emit_shared_core_contract(
    case_name: str,
    trader_factory: TraderFactory,
    context_factory: Callable[[], dict[str, object]],
    ohlcv: pd.DataFrame,
    expected_mode: str,
    expected_action: str,
    position_check: Callable[[float], bool],
) -> None:
    _ = case_name
    trader = trader_factory()
    context = context_factory()
    out = trader.generate_signals(ohlcv, portfolio_context=context)

    assert str(out.get("action") or "") == expected_action
    assert position_check(float(out.get("position") or 0.0))
    assert float(out.get("confidence") or 0.0) >= 0.0
    assert bool(out.get("seat_state_applied")) is True
    actual_mode = str(out.get("seat_action_mode") or "")
    assert actual_mode == expected_mode
    expected_reason_prefix = "held_add" if expected_action == "buy" else expected_mode
    if expected_reason_prefix in {"active_buy", "limited_buy", "blocked"}:
        expected_reason_prefix = "held_add"
    reasoning = str(out.get("reasoning") or "")
    assert f"{expected_reason_prefix}_minimal" in reasoning
    assert "sellable=" in reasoning
    assert "locked=" in reasoning
    assert "current_position_ratio=" in reasoning
    assert "avg_cost=" in reasoning
    if expected_action == "buy":
        assert "approved_buying_power=" in reasoning
        assert "deployable_cash=" in reasoning
    raw_snapshot = out.get("held_reasoning_snapshot")
    snapshot = raw_snapshot if isinstance(raw_snapshot, dict) else {}
    assert str(snapshot.get("reasoning_key") or "") == f"{expected_reason_prefix}_minimal"
    raw_style_metrics = snapshot.get("style_metrics")
    style_metrics = raw_style_metrics if isinstance(raw_style_metrics, dict) else {}
    assert style_metrics
    assert _require_float(snapshot.get("sellable_shares") or 0) >= 0.0
    assert _require_float(snapshot.get("locked_shares_today") or 0) >= 0.0
    assert _require_float(snapshot.get("current_position_ratio") or 0) >= 0.0
    assert _require_float(snapshot.get("avg_cost") or 0) >= 0.0
    if expected_mode == "held_reduce":
        assert str(snapshot.get("target_position_label") or "") == "reduce_target"
        assert _require_float(snapshot.get("target_position") or 0) > 0.0
    if expected_action == "buy":
        assert str(snapshot.get("target_position_label") or "") == "desired_target"
        assert _require_float(snapshot.get("target_position") or 0) > 0.0
        assert _require_float(snapshot.get("approved_buying_power") or 0) >= 0.0
        assert _require_float(snapshot.get("deployable_cash") or 0) >= 0.0

    raw_pos = out.get("current_symbol_position")
    pos = raw_pos if isinstance(raw_pos, dict) else {}
    raw_expected_pos = context.get("current_symbol_position")
    expected_pos = raw_expected_pos if isinstance(raw_expected_pos, dict) else {}
    assert str(pos.get("symbol") or "") == str(expected_pos.get("symbol") or "")
    assert str(pos.get("owner_trader") or "") == str(expected_pos.get("owner_trader") or "")
    assert str(pos.get("seat_id") or "") == str(expected_pos.get("seat_id") or "")
    assert bool(pos.get("has_position")) is True

    intended = out.get("local_intended_target_position_before_position_sizing")
    assert intended is not None
    intended_value = float(intended)
    if expected_action == "buy":
        assert intended_value > 0.0
    elif expected_mode == "held_keep":
        assert intended_value > 0.0
    elif expected_mode == "held_reduce":
        assert 0.0 < intended_value < 0.2
    else:
        assert intended_value == 0.0

    raw_features = out.get("seat_state_features")
    features = raw_features if isinstance(raw_features, dict) else {}
    assert _require_float(features.get("total_capital_estimate") or 0) > 0.0
    assert _require_float(features.get("deployable_cash_ratio") or 0) > 0.0
    assert _require_float(features.get("reserved_cash_ratio") or 0) > 0.0
    assert _require_float(features.get("approved_buying_power_ratio") or 0) > 0.0


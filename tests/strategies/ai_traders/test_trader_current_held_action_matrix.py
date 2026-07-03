"""
文件路径：tests/strategies/ai_traders/test_trader_current_held_action_matrix.py
文件名：test_trader_current_held_action_matrix.py
文件职责：写死 fix-rl-2 当前阶段的 held 动作矩阵，保护 4 个 trader 该一致的一致、该区别的区别，避免后续把 stable / explorer 实验能力错误扩散到其他 trader。
"""

from __future__ import annotations

import pandas as pd

from strategies.ai_traders.trader_explorer import ExplorerTrader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader


def _as_float(value: object) -> float:
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _make_stable_add_rows() -> pd.DataFrame:
    rows = []
    for idx in range(40):
        price = 10.0 + idx * 0.05
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": price + 0.02,
                "high": price + 0.05,
                "low": price - 0.05,
                "close": price,
                "volume": 1_000_000 + idx * 1_000,
            }
        )
    return pd.DataFrame(rows)


def _make_strong_hold_rows(symbol: str = "000001.SZ") -> pd.DataFrame:
    rows = []
    for idx in range(40):
        price = 10.0 + idx * 0.05
        rows.append(
            {
                "symbol": symbol,
                "open": price + 0.01,
                "high": price + 0.03,
                "low": price - 0.03,
                "close": price,
                "volume": 1_000_000 + idx * 500,
            }
        )
    return pd.DataFrame(rows)


def _make_explorer_experiment_rows() -> pd.DataFrame:
    rows = []
    for idx in range(1, 31):
        price = float(idx)
        rows.append(
            {
                "symbol": "000004.SZ",
                "open": price - 0.1,
                "high": price + 0.1,
                "low": price - 0.2,
                "close": price,
                "volume": 1_000_000.0,
            }
        )
    return pd.DataFrame(rows)


def test_stable_currently_allows_direct_minimal_held_add() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    out = trader.generate_signals(
        _make_stable_add_rows(),
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "status": "active",
                        "approved_buying_power": 40_000.0,
                        "deployable_cash": 45_000.0,
                        "reserved_cash": 10_000.0,
                        "committed_capital": 45_000.0,
                    }
                }
            },
            "current_symbol_position": {
                "symbol": "000001.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.2,
                "has_position": True,
            },
        },
    )

    assert str(out.get("action") or "") == "buy"
    assert "held_add_minimal" in str(out.get("reasoning") or "")
    assert str(out.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}


def test_stable_and_explorer_experiment_share_same_held_add_core_fields() -> None:
    stable = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    stable_context = {
        "seat_state_snapshot": {
            "seats": {
                "stable": {
                    "status": "active",
                    "approved_buying_power": 40_000.0,
                    "deployable_cash": 45_000.0,
                    "reserved_cash": 10_000.0,
                    "committed_capital": 45_000.0,
                }
            }
        },
        "current_symbol_position": {
            "symbol": "000001.SZ",
            "owner_trader": "stable",
            "seat_id": "stable",
            "shares_total": 100.0,
            "sellable_shares": 100.0,
            "locked_shares_today": 0.0,
            "avg_cost": 10.2,
            "has_position": True,
        },
    }
    explorer = ExplorerTrader({"position_size": 0.12})
    explorer_context = {
        "seat_state_snapshot": {
            "seats": {
                "explorer": {
                    "status": "active",
                    "approved_buying_power": 50_000.0,
                    "deployable_cash": 50_000.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 10_000.0,
                }
            }
        },
        "current_symbol_position": {
            "symbol": "000004.SZ",
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "shares_total": 1_000.0,
            "sellable_shares": 1_000.0,
            "locked_shares_today": 0.0,
            "avg_cost": 9.8,
            "has_position": True,
        },
        "experiment_flags": {"explorer_held_add": True},
    }

    cases = [
        (stable.generate_signals(_make_stable_add_rows(), portfolio_context=stable_context), stable_context),
        (explorer.generate_signals(_make_explorer_experiment_rows(), portfolio_context=explorer_context), explorer_context),
    ]

    for out, context in cases:
        expected_context = _as_dict(context.get("current_symbol_position"))
        expected_owner = str(expected_context.get("owner_trader") or "").strip()
        assert str(out.get("action") or "") == "buy"
        assert str(out.get("source") or "") == f"{expected_owner}.generate_signals"
        assert bool(out.get("seat_state_applied")) is True
        assert str(out.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}
        assert float(out.get("position") or 0.0) > 0.0
        assert float(out.get("local_intended_target_position_before_position_sizing") or 0.0) >= float(out.get("position") or 0.0)
        assert "held_add_minimal" in str(out.get("reasoning") or "")

        pos = _as_dict(out.get("current_symbol_position"))
        expected = _as_dict(context.get("current_symbol_position"))
        assert str(pos.get("symbol") or "") == str(expected.get("symbol") or "")
        assert str(pos.get("owner_trader") or "") == str(expected.get("owner_trader") or "")
        assert str(pos.get("seat_id") or "") == str(expected.get("seat_id") or "")
        assert bool(pos.get("has_position")) is True

        features = _as_dict(out.get("seat_state_features"))
        assert _as_float(features.get("total_capital_estimate")) > 0.0
        assert _as_float(features.get("deployable_cash_ratio")) >= 0.0
        assert _as_float(features.get("approved_buying_power_ratio")) >= 0.0


def test_trend_currently_allows_direct_minimal_held_add() -> None:
    trader = TrendTrader({"position_size": 0.15})
    context = {
        "seat_state_snapshot": {
            "seats": {
                "trend": {
                    "status": "active",
                    "approved_buying_power": 10_000.0,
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

    out = trader.generate_signals(_make_strong_hold_rows(), portfolio_context=context)
    assert str(out.get("action") or "") == "buy"
    assert str(out.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}
    assert "held_add_minimal" in str(out.get("reasoning") or "")
    assert str(out.get("source") or "") == "trend.generate_signals"


def test_opportunistic_currently_stays_on_keep_not_direct_held_add() -> None:
    trader = OpportunisticTrader({"position_size": 0.10})
    context = {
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

    out = trader.generate_signals(_make_strong_hold_rows(), portfolio_context=context)
    assert str(out.get("action") or "") == "hold"
    assert str(out.get("seat_action_mode") or "") == "held_keep"
    assert "held_keep_minimal" in str(out.get("reasoning") or "")
    assert "held_add_minimal" not in str(out.get("reasoning") or "")
    assert str(out.get("source") or "") == "opportunistic.generate_signals"




def test_opportunistic_currently_only_allows_held_add_under_experiment_flag() -> None:
    trader = OpportunisticTrader({"position_size": 0.10})
    base_context = {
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

    base = trader.generate_signals(_make_strong_hold_rows(), portfolio_context=base_context)
    experiment = trader.generate_signals(
        _make_strong_hold_rows(),
        portfolio_context={
            **base_context,
            "experiment_flags": {"opportunistic_held_add": True},
        },
    )

    assert str(base.get("action") or "") == "hold"
    assert str(base.get("seat_action_mode") or "") == "held_keep"
    assert "held_add_minimal" not in str(base.get("reasoning") or "")

    assert str(experiment.get("action") or "") == "buy"
    assert str(experiment.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}
    assert "held_add_minimal" in str(experiment.get("reasoning") or "")
    assert str(experiment.get("source") or "") == "opportunistic.generate_signals"

def test_explorer_currently_only_allows_held_add_under_experiment_flag() -> None:
    trader = ExplorerTrader({"position_size": 0.12})
    base_context = {
        "seat_state_snapshot": {
            "seats": {
                "explorer": {
                    "status": "active",
                    "approved_buying_power": 50_000.0,
                    "deployable_cash": 50_000.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 10_000.0,
                }
            }
        },
        "current_symbol_position": {
            "symbol": "000004.SZ",
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "shares_total": 1_000.0,
            "sellable_shares": 1_000.0,
            "locked_shares_today": 0.0,
            "avg_cost": 9.8,
            "has_position": True,
        },
    }

    base = trader.generate_signals(_make_explorer_experiment_rows(), portfolio_context=base_context)
    experiment = trader.generate_signals(
        _make_explorer_experiment_rows(),
        portfolio_context={
            **base_context,
            "experiment_flags": {"explorer_held_add": True},
        },
    )

    assert str(base.get("action") or "") == "hold"
    assert str(base.get("seat_action_mode") or "") == "held_keep"
    assert "held_add_minimal" not in str(base.get("reasoning") or "")

    assert str(experiment.get("action") or "") == "buy"
    assert str(experiment.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}
    assert "held_add_minimal" in str(experiment.get("reasoning") or "")
    assert str(experiment.get("source") or "") == "explorer.generate_signals"


def test_explorer_held_add_experiment_still_respects_runtime_budget_cap() -> None:
    trader = ExplorerTrader({"position_size": 0.12})
    context = {
        "seat_state_snapshot": {
            "seats": {
                "explorer": {
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 50_000.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 10_000.0,
                }
            }
        },
        "current_symbol_position": {
            "symbol": "000004.SZ",
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "shares_total": 1_000.0,
            "sellable_shares": 1_000.0,
            "locked_shares_today": 0.0,
            "avg_cost": 9.8,
            "has_position": True,
        },
        "experiment_flags": {"explorer_held_add": True},
    }

    out = trader.generate_signals(_make_explorer_experiment_rows(), portfolio_context=context)

    assert str(out.get("action") or "") == "hold"
    assert str(out.get("seat_action_mode") or "") == "held_keep"
    assert "held_add_minimal" not in str(out.get("reasoning") or "")
    assert "held_keep_minimal" in str(out.get("reasoning") or "")

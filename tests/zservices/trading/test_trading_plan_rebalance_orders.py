from __future__ import annotations

import pytest

import zservices.trading.trading_plan_generation_service as tpg


def _as_int(value: object) -> int:
    if not isinstance(value, int | float | str):
        raise AssertionError(f"Expected integer-like value, got {type(value).__name__}")
    return int(value)


def test_build_executable_orders_explicit_sell_then_buys_using_proceeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Patch SSOT data manager + price lookup so the test is deterministic and local-only.
    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())

    def _fake_last_close_price(
        *,
        data_manager: object,
        symbol: str,
        as_of_date: str,
        lookback_days: int = 30,
    ) -> float:
        _ = data_manager
        _ = symbol
        _ = as_of_date
        _ = lookback_days
        # Same price for all symbols keeps math simple.
        return 10.0

    monkeypatch.setattr(tpg, "try_get_last_close_price", _fake_last_close_price)

    cfg = tpg.TradingPlanGenerationConfig(
        total_value_default=10_000.0,
        max_position_size=1.0,
    )

    # No cash, but we hold AAA. Upstream must emit an explicit sell-to-zero target
    # before order builder may rotate proceeds into BBB.
    portfolio = {"cash": 0.0, "total_value": 10_000.0}
    shares_by_symbol = {"AAA": 1000.0}
    signals: dict[str, dict[str, object]] = {
        "AAA": {"target_position": 0.0, "signal_action": "sell"},
        "BBB": {"target_position": 0.9},
    }

    orders, diag = tpg.build_executable_orders_from_signals(
        as_of_date="2026-01-26",
        cfg=cfg,
        portfolio=portfolio,
        shares_by_symbol=shares_by_symbol,
        signals=signals,
        risk_hard_limits=None,
        enable_rebalance=True,
    )

    assert isinstance(diag, dict)
    assert diag.get("rebalance_enabled") is True
    assert _as_int(diag.get("auto_sell_skipped_unmentioned_holdings") or 0) == 0
    assert diag.get("auto_sell_unmentioned_holdings_policy") == "disabled_requires_explicit_sell_signal"
    assert diag.get("order_count") == 2

    by = {(o.get("symbol"), o.get("action")): o for o in orders}
    assert ("AAA", "sell") in by
    assert ("BBB", "buy") in by
    assert _as_int(by[("AAA", "sell")]["quantity"]) == 1000
    assert _as_int(by[("BBB", "buy")]["quantity"]) == 900


def test_build_executable_orders_rebalance_does_not_auto_sell_unmentioned_holdings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())

    def _fake_last_close_price(
        *,
        data_manager: object,
        symbol: str,
        as_of_date: str,
        lookback_days: int = 30,
    ) -> float:
        _ = data_manager
        _ = symbol
        _ = as_of_date
        _ = lookback_days
        return 10.0

    monkeypatch.setattr(tpg, "try_get_last_close_price", _fake_last_close_price)

    cfg = tpg.TradingPlanGenerationConfig(
        total_value_default=10_000.0,
        max_position_size=1.0,
    )

    orders, diag = tpg.build_executable_orders_from_signals(
        as_of_date="2026-01-26",
        cfg=cfg,
        portfolio={"cash": 0.0, "total_value": 10_000.0},
        shares_by_symbol={"AAA": 1000.0},
        signals={"BBB": {"target_position": 0.9}},
        risk_hard_limits=None,
        enable_rebalance=True,
    )

    assert orders == []
    assert diag.get("rebalance_enabled") is True
    assert diag.get("order_count") == 0
    assert _as_int(diag.get("auto_sell_added") or 0) == 0
    assert _as_int(diag.get("auto_sell_skipped_unmentioned_holdings") or 0) == 1
    assert diag.get("auto_sell_unmentioned_holdings_policy") == "disabled_requires_explicit_sell_signal"


def test_build_executable_orders_buy_is_cash_feasible_with_transaction_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    # Patch SSOT data manager + price lookup so the test is deterministic and local-only.
    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())

    def _fake_last_close_price(
        *,
        data_manager: object,
        symbol: str,
        as_of_date: str,
        lookback_days: int = 30,
    ) -> float:
        _ = data_manager
        _ = symbol
        _ = as_of_date
        _ = lookback_days
        return 10.0

    monkeypatch.setattr(tpg, "try_get_last_close_price", _fake_last_close_price)

    # Use a deliberately large cost_rate so a naive sizing would overspend cash.
    cfg = tpg.TradingPlanGenerationConfig(
        total_value_default=10_000.0,
        max_position_size=1.0,
        commission=0.2,
        slippage=0.0,
    )

    portfolio = {"cash": 10_000.0, "total_value": 10_000.0}
    shares_by_symbol: dict[str, float] = {}
    signals = {"BBB": {"target_position": 0.9}}

    orders, diag = tpg.build_executable_orders_from_signals(
        as_of_date="2026-01-26",
        cfg=cfg,
        portfolio=portfolio,
        shares_by_symbol=shares_by_symbol,
        signals=signals,
        risk_hard_limits=None,
        enable_rebalance=False,
    )

    assert isinstance(diag, dict)
    assert diag.get("status") == "success"
    assert diag.get("order_count") == 1
    assert _as_int(diag.get("buy_qty_adjusted_count") or 0) >= 1

    # Cash-feasible under: required ~= qty*price*(1+cost_rate) <= cash*0.99
    # cash=10000, price=10, cost_rate=0.2 => max_qty=floor(9900/12/100)*100 = 800
    assert orders[0]["symbol"] == "BBB"
    assert orders[0]["action"] == "buy"
    assert _as_int(orders[0]["quantity"]) == 800

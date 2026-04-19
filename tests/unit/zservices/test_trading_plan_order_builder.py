"""
文件路径：tests/unit/zservices/test_trading_plan_order_builder.py
文件名：test_trading_plan_order_builder.py
文件职责：
- 回归保护：订单层必须尊重席位预算，避免产生注定会被执行层拒绝的买单；
- 验证同席位卖出释放资金后，后续买单仍可复用释放的预算。
"""

from __future__ import annotations


def test_order_builder_caps_buys_by_seat_budget(monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "_try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m._build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 30000.0, "total_value": 30000.0},
        shares_by_symbol={},
        signals={
            "000001.SZ": {"target_position": 0.8, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.8, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 5000.0,
                    "deployable_cash": 5000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    total_buy_value = sum(float(row.get("value") or 0.0) for row in orders if str(row.get("action") or "") == "buy")
    assert total_buy_value <= 5000.0 + 1e-9
    guard = diag.get("seat_budget_guard") if isinstance(diag.get("seat_budget_guard"), dict) else {}
    assert guard.get("enabled") is True
    assert int(diag.get("seat_budget_buy_qty_adjusted_count") or 0) >= 1


def test_order_builder_allows_sell_then_buy_with_same_seat_budget(monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "_try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 10.0,
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m._build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 0.0, "total_value": 10000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={
            "000001.SZ": {"target_position": 0.0, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.5, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        enable_rebalance=False,
    )

    actions = [str(row.get("action") or "") for row in orders]
    assert "sell" in actions
    assert "buy" in actions
    guard = diag.get("seat_budget_guard") if isinstance(diag.get("seat_budget_guard"), dict) else {}
    remaining = guard.get("remaining_by_seat") if isinstance(guard.get("remaining_by_seat"), dict) else {}
    assert float(remaining.get("stable") or 0.0) >= 0.0


def test_order_builder_allows_sell_but_blocks_buy_under_risk_sell_only(monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(
        m,
        "_try_get_last_close_price",
        lambda data_manager, symbol, as_of_date: 10.0,
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m._build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 0.0, "total_value": 20000.0},
        shares_by_symbol={"000001.SZ": 1000.0},
        signals={
            "000001.SZ": {"target_position": 0.0, "owner_trader": "stable", "seat_id": "stable"},
            "000002.SZ": {"target_position": 0.4, "owner_trader": "stable", "seat_id": "stable"},
        },
        seat_state_snapshot={
            "seats": {
                "stable": {
                    "owner_trader": "stable",
                    "status": "active",
                    "approved_buying_power": 5000.0,
                    "deployable_cash": 5000.0,
                    "reserved_cash": 0.0,
                }
            }
        },
        risk_hard_limits={
            "status": "risk_blocked",
            "effective_position_limit": 0.0,
            "trade_permissions": {
                "allow_new_buy": False,
                "allow_reduce_sell": True,
                "allow_hold": True,
                "permission_mode": "sell_only",
            },
        },
        enable_rebalance=False,
    )

    actions = [str(row.get("action") or "") for row in orders]
    assert actions == ["sell"]
    permissions = diag.get("risk_trade_permissions") if isinstance(diag.get("risk_trade_permissions"), dict) else {}
    assert permissions.get("permission_mode") == "sell_only"
    assert int(diag.get("risk_permission_buy_blocked_count") or 0) >= 1
    assert int(diag.get("risk_permission_sell_blocked_count") or 0) == 0


def test_order_builder_allows_signal_budget_fallback_when_snapshot_is_limited(monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "_try_get_last_close_price", lambda data_manager, symbol, as_of_date: 30.0)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )
    orders, diag = m._build_executable_orders_from_signals(
        as_of_date="2026-01-08",
        cfg=cfg,
        portfolio={"cash": 30000.0, "total_value": 100000.0},
        shares_by_symbol={},
        signals={
            "000001.SZ": {
                "target_position": 0.4,
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_budget_ok": True,
                "approved_buying_power": 5000.0,
                "deployable_cash": 5000.0,
            },
        },
        seat_state_snapshot={
            "seats": {
                "trend": {
                    "owner_trader": "trend",
                    "status": "limited",
                    "approved_buying_power": 5000.0,
                    "deployable_cash": 5000.0,
                    "reserved_cash": 0.0,
                    "constraints_applied": ["no_owned_signals_today"],
                }
            }
        },
        enable_rebalance=False,
    )

    buys = [row for row in orders if str(row.get("action") or "") == "buy"]
    assert len(buys) == 1
    assert float(buys[0].get("value") or 0.0) <= 5000.0 + 1e-9
    assert int(diag.get("seat_budget_signal_fallback_count") or 0) >= 1
    preview = diag.get("seat_budget_signal_fallback_preview")
    assert isinstance(preview, list) and preview

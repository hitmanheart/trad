"""
文件路径：tests/unit/zservices/test_account_positions_schema.py
文件名：test_account_positions_schema.py
文件职责：保护 account_config.positions 长期 schema，避免股数与仓位权重被误读。
"""

from __future__ import annotations

import pytest


def _dict_or_empty(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, dict) else {}


def _dict_list_or_empty(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def test_portfolio_snapshot_reports_dict_positions_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    portfolio, shares_by_symbol, diag = m.build_portfolio_snapshot(
        cfg=m.TradingPlanGenerationConfig(total_value_default=100000.0),
        as_of_date="2026-01-08",
        account_config={
            "total_value": 100000.0,
            "available_cash": 80000.0,
            "positions": {"000001.SZ": {"shares": 1000.0, "cost_price": 8.0}},
        },
    )

    assert diag["positions_schema_version"] == "account_positions_v1"
    assert diag["positions_schema_detected"] == "account_positions_v1"
    assert diag["dict_positions_count"] == 1
    assert diag["legacy_float_positions_count"] == 0
    assert shares_by_symbol == {"000001.SZ": 1000.0}
    assert portfolio["positions"] == {"000001.SZ": 0.1}


def test_portfolio_snapshot_keeps_legacy_float_as_observable_share_count(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    portfolio, shares_by_symbol, diag = m.build_portfolio_snapshot(
        cfg=m.TradingPlanGenerationConfig(total_value_default=100000.0),
        as_of_date="2026-01-08",
        account_config={
            "total_value": 100000.0,
            "available_cash": 80000.0,
            "positions": {"000001.SZ": 1000.0},
        },
    )

    assert diag["positions_schema_version"] == "account_positions_v1"
    assert diag["positions_schema_detected"] == "legacy_float_share_count"
    assert diag["dict_positions_count"] == 0
    assert diag["legacy_float_positions_count"] == 1
    assert diag["legacy_float_positions_symbols"] == ["000001.SZ"]
    assert shares_by_symbol == {"000001.SZ": 1000.0}
    assert portfolio["positions"] == {"000001.SZ": 0.1}


def test_portfolio_snapshot_reports_mixed_positions_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    _portfolio, shares_by_symbol, diag = m.build_portfolio_snapshot(
        cfg=m.TradingPlanGenerationConfig(total_value_default=100000.0),
        as_of_date="2026-01-08",
        account_config={
            "total_value": 100000.0,
            "available_cash": 80000.0,
            "positions": {
                "000001.SZ": {"shares": 1000.0, "cost_price": 8.0},
                "000002.SZ": 200.0,
                "000003.SZ": "bad",
            },
        },
    )

    assert diag["positions_schema_detected"] == "mixed_dict_and_legacy_float"
    assert diag["dict_positions_count"] == 1
    assert diag["legacy_float_positions_count"] == 1
    assert diag["invalid_positions_count"] == 1
    assert shares_by_symbol == {"000001.SZ": 1000.0, "000002.SZ": 200.0}


def test_portfolio_snapshot_exposes_purchase_lots_in_position_details(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)

    portfolio, _shares_by_symbol, diag = m.build_portfolio_snapshot(
        cfg=m.TradingPlanGenerationConfig(total_value_default=100000.0),
        as_of_date="2026-01-08",
        account_config={
            "total_value": 100000.0,
            "available_cash": 80000.0,
            "positions": {
                "000001.SZ": {
                    "shares": 1000.0,
                    "cost_price": 8.0,
                    "seat_holdings": [
                        {
                            "owner_trader": "default",
                            "purchase_lots": [
                                {"buy_date": "2026-01-06", "quantity": 600.0, "cost_price": 7.8},
                                {"buy_date": "2026-01-08", "quantity": 400.0, "cost_price": 8.3},
                            ],
                        }
                    ],
                }
            },
        },
    )

    position_details = _dict_or_empty(portfolio.get("position_details"))
    row = _dict_or_empty(position_details.get("000001.SZ"))
    lots = _dict_list_or_empty(row.get("purchase_lots"))

    assert diag["position_details_symbol_count"] == 1
    assert diag["purchase_lot_symbols_from_positions"] == ["000001.SZ"]
    assert len(lots) == 2
    assert lots[0]["buy_date"] == "2026-01-06"


def test_seat_holdings_from_events_preserves_remaining_purchase_lots() -> None:
    from datetime import date

    from zservices.accounting.account_snapshot_service import _build_seat_holdings_from_events

    events = [
        {
            "event_id": "buy-1",
            "event_time": "2026-01-06T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 600.0,
                "price": 7.8,
                "fees_total": 1.0,
                "owner_trader": "trend",
                "seat_id": "trend",
            },
        },
        {
            "event_id": "buy-2",
            "event_time": "2026-01-08T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 400.0,
                "price": 8.3,
                "fees_total": 1.0,
                "owner_trader": "trend",
                "seat_id": "trend",
            },
        },
        {
            "event_id": "sell-1",
            "event_time": "2026-01-09T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "sell",
                "quantity": 500.0,
                "price": 8.5,
                "fees_total": 1.0,
                "owner_trader": "trend",
                "seat_id": "trend",
            },
        },
    ]

    holdings, missing_fees = _build_seat_holdings_from_events(
        events=events,
        as_of_date=date(2026, 1, 9),
    )

    row = holdings["000001.SZ"][0]
    lots = _dict_list_or_empty(row.get("purchase_lots"))
    assert missing_fees == []
    assert row["shares_total"] == 500.0
    assert [(lot["buy_date"], lot["quantity"]) for lot in lots] == [
        ("2026-01-06", 100.0),
        ("2026-01-08", 400.0),
    ]

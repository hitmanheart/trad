# 路径: tests/unit/zservices/test_trading_plan_generation_holdings_scope.py
# 文件: test_trading_plan_generation_holdings_scope.py
# 职责: 验证单席订单构建不会读取其他席位持仓。

from __future__ import annotations


def test_formal_seat_order_builder_reads_only_its_owned_positions() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_generate import (
        _resolve_order_builder_holdings_scope,
    )

    ledger = {
        "seats": {
            "stable": {"positions": {"600900.SH": {"shares_total": 300}}},
            "trend": {"positions": {}},
        }
    }
    shares, diagnostics = _resolve_order_builder_holdings_scope(
        trader_type="trend",
        account_shares_by_symbol={"600900.SH": 300.0},
        seat_state_snapshot={"artifacts": {"seat_ledger_last_path": "seat-ledger.json"}},
        try_load_json=lambda path: ledger if path == "seat-ledger.json" else {},
    )

    assert shares == {}
    assert diagnostics["scope"] == "seat_owned"
    assert diagnostics["owned_symbol_count"] == 0


def test_default_team_order_builder_keeps_account_net_holdings() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_generate import (
        _resolve_order_builder_holdings_scope,
    )

    shares, diagnostics = _resolve_order_builder_holdings_scope(
        trader_type="default",
        account_shares_by_symbol={"600900.SH": 300.0},
        seat_state_snapshot={"artifacts": {"seat_ledger_last_path": "seat-ledger.json"}},
        try_load_json=lambda _path: {},
    )

    assert shares == {"600900.SH": 300.0}
    assert diagnostics["scope"] == "account_total"

"""
文件路径：tests/unit/zui/test_trading_plan_page_view_models.py
文件名：test_trading_plan_page_view_models.py
文件职责：保护 TradingPlan UI view model 只读派生展示字段，不反向改写正式计划。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, cast

from zui.pages.trading_plan_page import _build_trader_raw_plan_compare_view


def test_trader_raw_plan_compare_view_is_readonly_and_does_not_write_back() -> None:
    full_plan = {
        "portfolio": {
            "total_value": 100000.0,
            "available_cash": 70000.0,
            "position_value": 30000.0,
        },
        "signals": [
            {
                "symbol": "AAA.SZ",
                "owner_trader": "stable",
                "source_traders": ["stable"],
                "local_intended_target_position_before_position_sizing": 0.12,
                "policy_original_target_position": 0.10,
                "target_position": 0.05,
                "override_reason": "position_sizing_cap",
            }
        ],
        "trading_plan": {
            "orders": [{"symbol": "AAA.SZ", "action": "buy", "value": 5000.0}],
            "total_value": 5000.0,
        },
    }
    before = deepcopy(full_plan)

    view = _build_trader_raw_plan_compare_view(full_plan)

    assert full_plan == before
    assert view["available"] is True
    raw_layer = view["raw_layer"]
    rows = cast(list[dict[str, Any]], raw_layer["rows"])
    raw_row = rows[0]
    assert raw_row["raw_target_position"] == 0.12
    assert raw_row["formal_target_position"] == 0.05
    signals = cast(list[dict[str, Any]], full_plan["signals"])
    assert "raw_target_position" not in signals[0]
    assert "formal_target_position" not in signals[0]

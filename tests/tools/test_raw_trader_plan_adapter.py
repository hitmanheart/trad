"""
File path: tests/tools/test_raw_trader_plan_adapter.py
File name: test_raw_trader_plan_adapter.py
File responsibility: Regression tests for research-only RAW trader plan adapter semantics.
"""

from __future__ import annotations

from tools.diagnostics.build_raw_trader_plan_adapter_smoke import _convert_one_plan


def test_raw_adapter_preserves_direction_in_non_executable_order_preview() -> None:
    converted = _convert_one_plan(
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "trend",
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "stable",
                    "local_intended_target_position_before_position_sizing": 0.05,
                    "local_action_intent_before_h3_team_gate_orders": "reduce",
                },
                {
                    "symbol": "000003.SZ",
                    "owner_trader": "explorer",
                    "local_intended_target_position_before_position_sizing": 0.1,
                },
            ]
        }
    )

    orders = converted["trading_plan"]["orders"]
    assert [row["action"] for row in orders] == ["buy", "sell"]
    assert all(row["source"] == "local_learning_intent_shadow_adapter_direction_preview" for row in orders)
    diagnostics = converted["diagnostics"]["raw_trader_adapter"]
    assert diagnostics["order_preview_count"] == 2
    assert diagnostics["order_preview_unresolved_action_count"] == 1
    assert diagnostics["order_preview_execution_semantic"] == "non_executable_direction_preview_only"


def test_raw_adapter_seat_cap_uses_frozen_signal_scale() -> None:
    converted = _convert_one_plan(
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "trend",
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "seat_to_account_position_scale": 0.25,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                }
            ]
        },
        capital_scope="seat_cap",
    )

    signal = converted["signals"][0]
    assert signal["target_position"] == 0.05
    assert signal["raw_target_position_before_capital_scope"] == 0.2
    assert signal["raw_capital_scope_scale"] == 0.25
    assert signal["policy_scope"] == "local_learning_intent_shadow_frozen_seat_cap"
    assert converted["diagnostics"]["raw_trader_adapter"]["raw_capital_scope"] == "seat_cap"
    assert converted["diagnostics"]["raw_trader_adapter"]["is_rl_pre_downstream_action"] is False

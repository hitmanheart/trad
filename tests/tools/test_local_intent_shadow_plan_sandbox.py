"""
File path: tests/tools/test_local_intent_shadow_plan_sandbox.py
File name: test_local_intent_shadow_plan_sandbox.py
File responsibility: Regression tests for research-only local intent shadow plan semantics.
"""

from __future__ import annotations

import pytest

from tools.diagnostics.build_local_intent_shadow_plan_sandbox import _convert_one_plan


def _local_source() -> dict[str, str]:
    return {
        "local_intended_target_position_source": "learning_intent_independent_producer_shadow_v1",
    }


def test_local_intent_shadow_preserves_direction_in_non_executable_order_preview() -> None:
    converted = _convert_one_plan(
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "trend",
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                    **_local_source(),
                },
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "stable",
                    "local_intended_target_position_before_position_sizing": 0.05,
                    "local_action_intent_before_h3_team_gate_orders": "reduce",
                    **_local_source(),
                },
                {
                    "symbol": "000003.SZ",
                    "owner_trader": "explorer",
                    "local_intended_target_position_before_position_sizing": 0.1,
                    **_local_source(),
                },
            ]
        }
    )

    orders = converted["trading_plan"]["orders"]
    assert [row["action"] for row in orders] == ["buy", "sell"]
    assert all(row["source"] == "local_learning_intent_shadow_adapter_direction_preview" for row in orders)
    diagnostics = converted["diagnostics"]["local_intent_shadow_adapter"]
    assert diagnostics["order_preview_count"] == 2
    assert diagnostics["order_preview_unresolved_action_count"] == 1
    assert diagnostics["order_preview_execution_semantic"] == "non_executable_direction_preview_only"


def test_local_intent_shadow_seat_cap_uses_frozen_signal_scale() -> None:
    converted = _convert_one_plan(
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "trend",
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "seat_to_account_position_scale": 0.25,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                    **_local_source(),
                }
            ]
        },
        capital_scope="seat_cap",
    )

    signal = converted["signals"][0]
    assert signal["target_position"] == 0.05
    assert signal["local_intent_shadow_target_before_capital_scope"] == 0.2
    assert signal["local_intent_shadow_capital_scope_scale"] == 0.25
    assert signal["policy_scope"] == "local_learning_intent_shadow_frozen_seat_cap"
    assert converted["diagnostics"]["local_intent_shadow_adapter"]["capital_scope"] == "seat_cap"
    assert converted["diagnostics"]["local_intent_shadow_adapter"]["is_rl_pre_downstream_action"] is False


def test_local_intent_shadow_rejects_formal_target_fallback() -> None:
    with pytest.raises(ValueError, match="local_intent_shadow_target_evidence_invalid"):
        _convert_one_plan(
            {
                "signals": [
                    {
                        "symbol": "000001.SZ",
                        "target_position": 0.2,
                    }
                ]
            }
        )

"""
文件路径：tests/unit/zservices/trading/test_position_sizing_mode_governance_contract.py
文件名：test_position_sizing_mode_governance_contract.py
文件职责：固定 PositionSizing Bayes/Kelly 治理默认契约，避免多个消费者读到不同口径。
"""

from __future__ import annotations

from zservices.trading.position_sizing_mode_governance_contract import (
    get_position_sizing_mode_governance_contract,
)


def test_position_sizing_mode_governance_contract_defaults_are_stable() -> None:
    contract = get_position_sizing_mode_governance_contract()

    policy = contract["policy"]
    compare = contract["compare"]
    ui_notification = contract["ui_notification"]

    assert isinstance(policy, dict)
    assert policy["mode_a"] == "kelly_cap_only"
    assert policy["mode_b"] == "bayes_kelly"
    assert policy["min_valid_windows"] == 8
    assert policy["max_age_days"] == 21

    assert isinstance(compare, dict)
    assert compare["cadence_weeks"] == 1
    assert compare["max_windows"] == 52
    assert compare["eval_horizon_trading_days"] == 60
    assert compare["apply_mode"] == "enforce"
    assert compare["overwrite_plans"] is False

    assert isinstance(ui_notification, dict)
    assert (
        ui_notification["source"]
        == "weekly_governance_review.position_sizing_auto_review"
    )

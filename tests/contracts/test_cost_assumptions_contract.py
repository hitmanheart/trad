"""
成本/滑点假设契约测试（RL）

目标（人话）：
- 防止未来有人“就地改 dict 结构”，导致 manifest 落盘口径漂移。
- 通过最小契约 + 单测 fail-fast，让新增/修改字段必须显式更新契约。
"""

from __future__ import annotations

import pytest

from share.contracts.cost_assumptions_contract import (
    build_a_share_rate_only_fee_assumptions,
    build_a_share_reward_fee_assumptions,
    build_env_cost_proxy_snapshot,
    estimate_a_share_trade_fee_rate_only,
    estimate_a_share_trade_fee_reward,
)


def test_build_env_cost_proxy_snapshot_shape_and_defaults() -> None:
    s = build_env_cost_proxy_snapshot(
        reward_mode_effective="log_return",
        turnover_penalty_coef=0.0001,
        invalid_action_penalty=0.001,
        slippage_model="none",
        notes="x",
    )
    assert set(s.keys()) == {
        "reward_mode_effective",
        "turnover_penalty_coef",
        "invalid_action_penalty",
        "slippage_model",
        "slippage_model_enabled",
        "notes",
    }
    assert s["slippage_model"] == "none"
    assert s["slippage_model_enabled"] is False


def test_build_env_cost_proxy_snapshot_rejects_unknown_slippage_model() -> None:
    with pytest.raises(ValueError):
        build_env_cost_proxy_snapshot(
            reward_mode_effective="log_return",
            turnover_penalty_coef=0.0001,
            invalid_action_penalty=0.001,
            slippage_model="vwap",
            notes="x",
        )


def test_build_a_share_rate_only_fee_assumptions_defaults() -> None:
    ass = build_a_share_rate_only_fee_assumptions()
    assert ass == {
        "model_name": "rate_only_min0",
        "commission": 0.00018,
        "stamp_duty_rate": 0.001,
        "transfer_fee_rate": 0.00002,
        "min_commission": 0.0,
    }


def test_build_a_share_reward_fee_assumptions_defaults() -> None:
    ass = build_a_share_reward_fee_assumptions()
    assert ass == {
        "model_name": "broker_min5_v1",
        "commission": 0.00018,
        "stamp_duty_rate": 0.001,
        "transfer_fee_rate": 0.00002,
        "min_commission": 5.0,
    }


def test_estimate_a_share_trade_fee_rate_only_matches_expected_rules() -> None:
    ass = build_a_share_rate_only_fee_assumptions()
    buy_sz = estimate_a_share_trade_fee_rate_only(
        symbol="000001.SZ",
        side="buy",
        trade_value=20_000.0,
        assumptions=ass,
    )
    sell_sh = estimate_a_share_trade_fee_rate_only(
        symbol="600000.SH",
        side="sell",
        trade_value=20_000.0,
        assumptions=ass,
    )
    assert abs(float(buy_sz) - 3.6) < 1e-9
    assert abs(float(sell_sh) - 24.0) < 1e-9


def test_estimate_a_share_trade_fee_reward_applies_min_commission() -> None:
    ass = build_a_share_reward_fee_assumptions()
    buy_sz = estimate_a_share_trade_fee_reward(
        symbol="000001.SZ",
        side="buy",
        trade_value=20_000.0,
        assumptions=ass,
    )
    sell_sh = estimate_a_share_trade_fee_reward(
        symbol="600000.SH",
        side="sell",
        trade_value=20_000.0,
        assumptions=ass,
    )
    assert abs(float(buy_sz) - 5.0) < 1e-9
    assert abs(float(sell_sh) - 25.4) < 1e-9

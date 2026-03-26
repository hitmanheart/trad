"""
成本/滑点假设契约测试（RL）

目标（人话）：
- 防止未来有人“就地改 dict 结构”，导致 manifest 落盘口径漂移。
- 通过最小契约 + 单测 fail-fast，让新增/修改字段必须显式更新契约。
"""

from __future__ import annotations

import pytest

from share.contracts.cost_assumptions_contract import build_env_cost_proxy_snapshot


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

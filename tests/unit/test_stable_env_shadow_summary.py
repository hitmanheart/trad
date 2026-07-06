"""
文件路径：tests/unit/test_stable_env_shadow_summary.py
文件名：test_stable_env_shadow_summary.py
文件职责：保护 S3 stable env shadow 只读摘要的类型边界和禁止用途红线。
"""

from __future__ import annotations

from typing import get_type_hints

from zservices.preflight.stable_env_shadow_summary import (
    StableEnvShadowSummary,
    build_stable_env_shadow_summary,
)


def test_stable_env_shadow_summary_keeps_typed_readout_boundary() -> None:
    hints = get_type_hints(build_stable_env_shadow_summary)
    assert hints["return"] is StableEnvShadowSummary


def test_stable_env_shadow_summary_keeps_forbidden_use_redlines() -> None:
    out = build_stable_env_shadow_summary(
        market_breadth_crosscheck={
            "market_state_crosscheck": {
                "signal": "GREEN",
                "no_behavior_change": True,
            },
            "health_state": "healthy",
        },
        sector_resonance_shadow={
            "status": "ready",
            "latest": {"sector_heat_resonance_score": 0.2},
            "no_behavior_change": True,
        },
    )

    assert out["facts_only"] is True
    assert out["no_behavior_change"] is True
    assert out["stable_env_shadow_hint"] == "risk_on_confirmed"
    assert "orders" in out["forbidden_uses"]
    assert "rl_reward_observation_action_label_serving" in out["forbidden_uses"]

"""
文件路径：tests/unit/share/utils/test_market_env_gating_adapter.py
文件名：test_market_env_gating_adapter.py
文件职责：契约测试：验证 market_env -> state_probabilities(4维) 的薄适配逻辑稳定、可复现、无 torch 依赖。
"""

from __future__ import annotations

from share.utils.market_env_gating_adapter import coerce_state_probabilities_4


def test_coerce_state_probabilities_4_returns_uniform_on_invalid_input() -> None:
    assert coerce_state_probabilities_4(None) == [0.25, 0.25, 0.25, 0.25]
    assert coerce_state_probabilities_4({"state_probabilities": "bad"}) == [0.25, 0.25, 0.25, 0.25]


def test_coerce_state_probabilities_4_passthrough_list_4() -> None:
    out = coerce_state_probabilities_4({"state_probabilities": [0.1, 0.2, 0.3, 0.4]})
    assert out == [0.1, 0.2, 0.3, 0.4]


def test_coerce_state_probabilities_4_aggregates_probability_distribution() -> None:
    out = coerce_state_probabilities_4(
        {
            "probability_distribution": {
                "trend_up": 0.7,
                "neutral": 0.2,
                "unknown": 0.1,
            }
        }
    )
    # Expected bucket order: [trending, choppy, volatile, stable]
    assert abs(out[0] - 0.7) < 1e-12
    assert abs(out[3] - 0.3) < 1e-12
    assert abs(sum(out) - 1.0) < 1e-12


def test_coerce_state_probabilities_4_unknown_keys_fall_back_to_stable() -> None:
    out = coerce_state_probabilities_4({"probability_distribution": {"new_regime_x": 1.0}})
    assert out == [0.0, 0.0, 0.0, 1.0]

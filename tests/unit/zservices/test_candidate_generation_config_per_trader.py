"""
文件路径：tests/unit/zservices/test_candidate_generation_config_per_trader.py
文件名：test_candidate_generation_config_per_trader.py
主要功能/职责：验证 CandidateGeneration per-trader 配置合并契约（不造假值，仅 dict merge）。
"""

from __future__ import annotations

from zservices.trading.candidate_generation_config_registry import (
    resolve_candidate_generation_config_for_trader,
)


def test_resolve_candidate_generation_config_for_trader_merges_default_and_specific() -> None:
    base = {
        "score_field": "avg_amount_60d",
        "min_avg_amount_60d": 0.0,
        "per_trader": {
            "default": {
                "score_field": "float_mv",
                "min_avg_amount_60d": 1000.0,
            },
            "trend": {
                "min_return_20d": 0.05,
            },
        },
    }

    trend = resolve_candidate_generation_config_for_trader(base, trader_type="trend")
    assert trend["score_field"] == "float_mv"
    assert trend["min_avg_amount_60d"] == 1000.0
    assert trend["min_return_20d"] == 0.05

    stable = resolve_candidate_generation_config_for_trader(base, trader_type="stable")
    assert stable["score_field"] == "float_mv"
    assert stable["min_avg_amount_60d"] == 1000.0
    assert "min_return_20d" not in stable

    # 不应修改输入 dict
    assert base["score_field"] == "avg_amount_60d"

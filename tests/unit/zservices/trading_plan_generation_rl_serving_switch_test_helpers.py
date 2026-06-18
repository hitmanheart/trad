"""
文件路径：tests/unit/zservices/trading_plan_generation_rl_serving_switch_test_helpers.py
文件名：trading_plan_generation_rl_serving_switch_test_helpers.py
文件职责：承接 trading_plan_generation_rl_serving_switch 测试共用的行情样本与受保护字段常量，减少主测试文件重复定义。
"""

from __future__ import annotations

import pandas as pd

RANKED_SYMBOLS_PROTECTED_SIGNAL_FIELDS = (
    "target_position",
    "action_hint",
    "signal_action",
    "seat_action_mode",
    "policy_entry_score",
    "signal_strength",
    "orders",
    "positions",
    "reward",
    "observation",
    "action_space",
    "training_label",
)


def build_df() -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=90, freq="B")
    return pd.DataFrame(
        {
            "date": idx,
            "open": [10.0] * len(idx),
            "high": [10.0] * len(idx),
            "low": [10.0] * len(idx),
            "close": [10.0] * len(idx),
            "volume": [1_000_000] * len(idx),
        }
    )

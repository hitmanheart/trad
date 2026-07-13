"""
文件路径：tests/unit/strategies/test_small_strategy_logging_batch.py
文件名：test_small_strategy_logging_batch.py
文件职责：验证本轮小批量策略文件在关键路径下保持既有行为，并使用正式日志口径。
"""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from strategies.hook_trader import HookTrader
from strategies.moving_average_trader import MovingAverageTrader


def test_hook_trader_logs_hooks_and_sets_flags(
    caplog: pytest.LogCaptureFixture,
) -> None:
    trader = HookTrader(config={"name": "hook"})
    caplog.set_level(logging.INFO)

    trader._pre_decision_hooks({"price": 42})
    trader._post_decision_hooks({"price": 42}, {"action": "buy"})

    assert trader.pre_hook_called is True
    assert trader.post_hook_called is True
    assert "HookTrader: Pre-decision hook called with data:" in caplog.text
    assert "HookTrader: Post-decision hook called with decision:" in caplog.text


def test_moving_average_trader_logs_error_and_returns_hold_on_bad_input(
    caplog: pytest.LogCaptureFixture,
) -> None:
    trader = MovingAverageTrader(config={"short_window": 2, "long_window": 3})
    caplog.set_level(logging.ERROR)

    out = trader._core_decision_logic(pd.DataFrame({"oops": [1, 2, 3]}))

    assert out["action"] == "hold"
    assert out["confidence"] == 0.0
    assert "移动平均线策略决策逻辑执行失败:" in caplog.text

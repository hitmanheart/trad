"""
文件路径：tests/unit/strategies/test_small_strategy_logging_batch.py
文件名：test_small_strategy_logging_batch.py
文件职责：验证本轮小批量策略文件在关键路径下保持既有行为，并使用正式日志口径。
"""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from strategies.capital.canary_manager import CanaryManager
from strategies.hook_trader import HookTrader
from strategies.moving_average_trader import MovingAverageTrader


class _PolicyStub:
    def evaluate(self, champion: pd.DataFrame, challenger: pd.DataFrame, **kwargs):
        return {"decision": "PROMOTE", "reason": "edge", "score": 0.8}


def test_canary_manager_logs_decision_and_preserves_history(
    caplog: pytest.LogCaptureFixture,
) -> None:
    manager = CanaryManager(
        champion_strategy_id="champion-A",
        challenger_strategy_id="challenger-B",
        policy=_PolicyStub(),
    )
    caplog.set_level(logging.INFO)

    out = manager.run_evaluation(
        pd.DataFrame({"ret": [0.1, 0.2]}),
        pd.DataFrame({"ret": [0.2, 0.3]}),
    )

    assert out["decision"] == "PROMOTE"
    assert len(manager.history) == 1
    assert "Evaluation complete. Decision: PROMOTE." in caplog.text
    assert "Decision recorded: PROMOTE" in caplog.text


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

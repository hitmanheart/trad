"""
文件路径：tests/unit/strategies/test_base_trader_logging.py
文件名：test_base_trader_logging.py
文件职责：覆盖 base_trader 中本轮 G004 日志位点，确保参数化日志替换后基类可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, cast

import pytest

from share.exceptions.core_exceptions import TraderStatusError
from strategies.base_trader import BaseTrader, TraderStatus


class _DummyTrader(BaseTrader):
    def _core_decision_logic(
        self,
        data: Any,
        market_data: Any = None,
        portfolio: Any = None,
        custom_params: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        _ = data, market_data, portfolio, custom_params, context
        return {"action": "buy", "confidence": 0.6, "timestamp": datetime.now()}


def test_base_trader_lifecycle_logging(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    trader = _DummyTrader({"name": "dummy"})
    assert "Trader 'dummy' created with status CREATED." in caplog.text

    caplog.clear()
    trader.initialize()
    assert "Trader dummy is initializing." in caplog.text
    assert "Trader 'dummy' status changed from CREATED to INITIALIZED" in caplog.text
    assert "Trader dummy has been initialized." in caplog.text

    caplog.clear()
    trader.shutdown()
    assert "Trader dummy is shutting down." in caplog.text
    assert "Trader 'dummy' status changed from INITIALIZED to STOPPED" in caplog.text

    caplog.clear()
    trader.status = TraderStatus.ERROR
    assert trader.recover() is True
    assert "Trader dummy is recovering from ERROR state." in caplog.text
    assert "Trader 'dummy' status changed from ERROR to RUNNING" in caplog.text

    caplog.clear()
    trader.status = TraderStatus.CREATED
    assert trader.recover() is False
    assert "Trader dummy is not in a recoverable state (current: CREATED)." in caplog.text


def test_base_trader_decision_and_error_logging(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    trader = _DummyTrader({"name": "dummy"})

    caplog.clear()
    decision = trader.make_decision({"price": 1})
    assert decision["reason"] == "Not in runnable state"
    assert "Attempting to make decision with data: {'price': 1}" in caplog.text
    assert "Trader dummy is not in a runnable state (current: CREATED). Aborting decision." in caplog.text

    caplog.clear()
    trader.initialize()
    caplog.clear()
    decision = trader.make_decision({"price": 1})
    assert decision["action"] == "buy"
    assert "Attempting to make decision with data: {'price': 1}" in caplog.text
    assert "METRICS: {\"action\": \"buy\", \"confidence\": 0.6}" in caplog.text
    assert "Trader 'dummy' status changed from INITIALIZED to RUNNING" in caplog.text

    caplog.clear()
    with pytest.raises(TraderStatusError):
        trader._transition_to(cast(Any, "bad-status"))
    assert "Attempted to transition to an invalid status type: <class 'str'>" in caplog.text

    caplog.clear()
    trader._handle_error(RuntimeError("boom"))
    assert "An error occurred during decision making: boom" in caplog.text

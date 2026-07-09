"""文件路径：tests/core/test_trading_context.py
文件名：test_trading_context.py
主要功能/职责：验证 TradingContext 不引入隐含"基准现金"缩放，避免资金口径脑裂。
"""

from __future__ import annotations

import inspect
from typing import cast, get_type_hints

import pytest

from zcore.domain.session import JsonDict, TradingSession
from zcore.domain.trading_context import TradingContext


def test_trading_context_size_positions_no_hidden_cash_baseline() -> None:
    ctx = TradingContext(config={})
    positions: dict[str, object] = {"000001.SZ": 0.1, "600000.SH": "0.2"}
    typed_positions = cast("dict[str, float]", positions)

    out0 = ctx.size_positions(typed_positions, cash=0.0)
    out1 = ctx.size_positions(typed_positions, cash=200000.0)

    assert out0["000001.SZ"] == pytest.approx(0.1)
    assert out0["600000.SH"] == pytest.approx(0.2)
    assert out1["000001.SZ"] == pytest.approx(0.1)
    assert out1["600000.SH"] == pytest.approx(0.2)


def test_domain_context_and_session_use_object_payload_boundaries() -> None:
    context_signature = inspect.signature(TradingContext)
    session_to_dict_signature = inspect.signature(TradingSession.to_dict)
    session_hints = get_type_hints(TradingSession.__init__)

    assert context_signature.parameters["config"].annotation != dict[str, object]
    assert session_hints["kwargs"] is object
    assert session_to_dict_signature.return_annotation == JsonDict


def test_trading_session_to_dict_preserves_parameters_results_and_logs() -> None:
    session = TradingSession(session_id="session-test", symbol="000001.SZ")
    session.results["status"] = "ok"
    session.add_log("started")
    payload = session.to_dict()

    assert payload["session_id"] == "session-test"
    assert payload["parameters"] == {"symbol": "000001.SZ"}
    assert payload["results"] == {"status": "ok"}
    assert isinstance(payload["logs"], list)

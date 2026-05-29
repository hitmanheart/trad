"""文件路径：tests/core/test_trading_context.py
文件名：test_trading_context.py
主要功能/职责：验证 TradingContext 不引入隐含“基准现金”缩放，避免资金口径脑裂。
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from zcore.domain.trading_context import TradingContext


def test_trading_context_size_positions_no_hidden_cash_baseline() -> None:
    ctx = TradingContext(config={})
    positions: dict[str, Any] = {"000001.SZ": 0.1, "600000.SH": "0.2"}
    typed_positions = cast("dict[str, float]", positions)

    out0 = ctx.size_positions(typed_positions, cash=0.0)
    out1 = ctx.size_positions(typed_positions, cash=200000.0)

    assert out0["000001.SZ"] == pytest.approx(0.1)
    assert out0["600000.SH"] == pytest.approx(0.2)
    assert out1["000001.SZ"] == pytest.approx(0.1)
    assert out1["600000.SH"] == pytest.approx(0.2)

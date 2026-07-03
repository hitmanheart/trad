"""
文件路径：tests/strategies/ai_traders/test_trader_trend_logging.py
文件名：test_trader_trend_logging.py
文件职责：验证 TrendTrader 在本轮日志治理后的关键路径日志与既有行为保持稳定。
"""

from __future__ import annotations

import logging
from typing import cast

import pandas as pd
import pytest

from strategies.ai_traders.trader_trend import TrendTrader


def _build_ohlcv(rows: int = 25) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "close": [100 + i for i in range(rows)],
            "volume": [1000 + i * 10 for i in range(rows)],
        }
    )


def test_trend_trader_logs_init_and_update_config(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    trader = TrendTrader({})
    trader.update_config({"foo": "bar"})

    assert "趋势交易者策略初始化完成，趋势窗口: 20天" in caplog.text
    assert "配置已更新:" in caplog.text


def test_generate_signals_logs_error_and_returns_hold_when_signal_build_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    trader = TrendTrader({})

    def _raise(_ohlcv):
        raise ValueError("boom")

    monkeypatch.setattr(trader, "_calculate_trend_signals", _raise)
    caplog.set_level(logging.ERROR)

    out = trader.generate_signals(_build_ohlcv())

    assert out == {"action": "hold", "position": 0.0, "confidence": 0.0}
    assert "生成交易信号时发生错误: boom" in caplog.text


def test_trend_trader_component_methods_log_errors_and_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    trader = TrendTrader({})
    caplog.set_level(logging.ERROR)

    trend_out = trader._calculate_trend_signals(pd.DataFrame({"volume": [1, 2, 3, 4, 5]}))
    momentum_out = trader._calculate_momentum_signals(pd.DataFrame({"foo": [1] * 10}))
    macd_line, macd_signal = trader._calculate_macd(None)  # type: ignore[arg-type]
    combine_out = trader._combine_signals(cast(dict[str, float], {"bad": "x"}), {})

    assert trend_out == {"ma_trend": 0.0, "price_trend": 0.0}
    assert momentum_out == {
        "price_momentum": 0.0,
        "volume_momentum": 0.0,
        "macd_momentum": 0.0,
    }
    assert macd_line.empty is True
    assert macd_signal.empty is True
    assert combine_out == {"action": "hold", "position": 0.0, "confidence": 0.0}
    assert "计算趋势信号时发生错误:" in caplog.text
    assert "计算动量信号时发生错误:" in caplog.text
    assert "计算MACD时发生错误:" in caplog.text
    assert "组合信号时发生错误:" in caplog.text

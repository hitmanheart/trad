"""
文件路径：tests/unit/zcore/test_market_env_trader_adapter_logging.py
文件名：test_market_env_trader_adapter_logging.py
文件职责：覆盖 zcore.adapters.market_env_trader_adapter 中本轮 G004 日志位点，确保参数化日志替换后异常降级语义保持稳定。
"""

from __future__ import annotations

import inspect
import logging
from unittest.mock import Mock

import pandas as pd
import pytest

from zcore.adapters.market_env_trader_adapter import JsonDict, MarketEnvTrader


def _build_trader_with_provider(provider: Mock) -> MarketEnvTrader:
    trader = object.__new__(MarketEnvTrader)
    trader.market_state_provider = provider
    trader.logger = logging.getLogger("tests.zcore.market_env_trader")
    return trader


def test_get_market_environment_logs_and_returns_neutral_on_provider_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    provider = Mock()
    provider.get_market_state_with_details.side_effect = RuntimeError("provider boom")
    trader = _build_trader_with_provider(provider)

    out = trader.get_market_environment(pd.DataFrame({"close": [1.0, 2.0]}))

    assert out == "neutral"
    assert "获取市场环境失败: provider boom" in caplog.text


def test_analyze_market_trend_logs_and_returns_error_payload_on_provider_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    provider = Mock()
    provider.get_market_state_with_details.side_effect = RuntimeError("trend boom")
    trader = _build_trader_with_provider(provider)

    out = trader.analyze_market_trend(pd.DataFrame({"close": [1.0, 2.0]}))

    assert out["status"] == "error"
    assert out["environment"] == "neutral"
    assert out["confidence"] == 0.0
    assert out["reason"] == "trend boom"
    assert "市场趋势分析失败: trend boom" in caplog.text


def test_market_env_trader_adapter_public_payload_annotations() -> None:
    assert inspect.signature(MarketEnvTrader.analyze_market_trend).return_annotation == JsonDict
    assert (
        inspect.signature(MarketEnvTrader.__init__).parameters["config"].annotation
        != dict[str, object] | None
    )

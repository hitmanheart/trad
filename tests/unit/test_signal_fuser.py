"""
文件路径：tests/unit/test_signal_fuser.py
文件名：test_signal_fuser.py
文件职责：验证 SignalFuser 在失败路径下保持既有回退语义，并使用正式日志口径。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from typing import cast

import pandas as pd
import pytest

from news.signal_fuser import SignalFuser
from zcore.market_state.state_provider import MarketStateProvider


class _ExplodingProvider:
    def get_current_market_state(self, **kwargs: object) -> str:
        raise RuntimeError("provider-down")


class _ExplodingCache:
    def get_data_from_cache(self, namespace: str, key: str) -> object:
        _ = namespace, key
        raise RuntimeError("cache-read-failed")

    def set(self, key: str, value: Mapping[str, object]) -> None:
        _ = key, value
        raise RuntimeError("cache-write-failed")


def test_signal_fuser_market_state_failure_logs_and_falls_back(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fuser = SignalFuser(config_path="news/config/signal_caps.json")
    fuser.set_market_state_provider(cast(MarketStateProvider, _ExplodingProvider()))
    caplog.set_level(logging.ERROR)

    regime = fuser._get_market_regime_auto(
        index_data=pd.DataFrame({"close": [1.0]}),
        fallback_regime="choppy",
    )

    assert regime == "choppy"
    assert "获取市场状态失败: provider-down" in caplog.text


def test_signal_fuser_cache_failures_log_and_return_none(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fuser = SignalFuser(config_path="news/config/signal_caps.json")
    fuser.set_data_cache(_ExplodingCache())
    caplog.set_level(logging.ERROR)

    cached = fuser.get_cached_fused_signal(date(2026, 1, 2))
    fuser.save_fused_signal_to_cache(date(2026, 1, 2), {"final_signal": 0.1})

    assert cached is None
    assert "加载缓存的融合信号失败: cache-read-failed" in caplog.text
    assert "将融合信号保存到缓存失败: cache-write-failed" in caplog.text


def test_signal_fuser_payload_annotations_and_clipping_behavior() -> None:
    fuser = SignalFuser(config_path="news/config/signal_caps.json")

    result = fuser.fuse_signals(
        base_signal=0.1,
        news_signal=1.0,
        signal_type="news",
        market_regime="choppy",
    )

    assert result["final_signal"] == pytest.approx(0.14)
    assert result["signal_contribution"] == pytest.approx(0.04)
    assert result["was_clipped"] is True
    assert fuser.get_clipping_stats()["clipped_count"] == 1
    assert SignalFuser.fuse_signals.__annotations__["return"] == dict[str, object]
    assert SignalFuser.get_audit_logs.__annotations__["return"] == list[dict[str, object]]

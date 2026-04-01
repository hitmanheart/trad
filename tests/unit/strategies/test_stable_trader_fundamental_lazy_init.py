"""
文件路径：tests/unit/strategies/test_stable_trader_fundamental_lazy_init.py
文件名：test_stable_trader_fundamental_lazy_init.py
文件职责：保护 StableTrader 阶段三退役时不在构造/建环境阶段隐式拉起 FundamentalAnalyzer，
并改为使用本地 daily_basic 正式口径服务承接历史基本面开关。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.ai_traders.trader_stable import StableTrader


def _build_ohlcv(rows: int = 80) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=rows, freq="D")
    base = np.linspace(10.0, 20.0, rows)
    return pd.DataFrame(
        {
            "open": base,
            "high": base + 0.3,
            "low": base - 0.3,
            "close": base + 0.1,
            "volume": np.linspace(1000.0, 2000.0, rows),
        },
        index=idx,
    )


def test_stable_trader_does_not_bootstrap_fundamental_analyzer_on_init(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class _DummyFundamentalAnalyzer:
        def __init__(self, config):  # noqa: ANN001
            calls.append(dict(config or {}))

    import strategies.fundamental_analyzer as fa_mod

    monkeypatch.setattr(fa_mod, "FundamentalAnalyzer", _DummyFundamentalAnalyzer)

    trader = StableTrader({"enable_fundamental": True, "fundamental_config": {"profile": "legacy"}})

    assert trader.enable_fundamental is True
    assert trader.fundamental_analyzer is None
    assert calls == []


def test_stable_trader_create_environment_uses_local_daily_basic_service_without_bootstrap(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class _DummyFundamentalAnalyzer:
        def __init__(self, config):  # noqa: ANN001
            calls.append(dict(config or {}))

    import strategies.fundamental_analyzer as fa_mod

    monkeypatch.setattr(fa_mod, "FundamentalAnalyzer", _DummyFundamentalAnalyzer)

    trader = StableTrader({"enable_fundamental": True, "fundamental_config": {"profile": "legacy"}})
    env = trader.create_environment(_build_ohlcv())

    assert trader.fundamental_analyzer is None
    assert bool(env.enable_fundamental) is True
    assert env.fundamental_analyzer is None
    assert env.fundamental_service is not None
    assert calls == []


def test_stable_trader_create_environment_ignores_manually_injected_legacy_analyzer() -> None:
    trader = StableTrader({"enable_fundamental": True, "fundamental_config": {"profile": "legacy"}})
    trader.fundamental_analyzer = object()

    env = trader.create_environment(_build_ohlcv())

    assert trader.fundamental_analyzer is not None
    assert bool(env.enable_fundamental) is True
    assert env.fundamental_service is not None
    assert env.fundamental_analyzer is None

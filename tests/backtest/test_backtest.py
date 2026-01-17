"""
File: tests/backtest/test_backtest.py
Purpose: Minimal smoke tests for backtest modules (importable, no side effects).

This path previously contained diagnostic-style tests (prints, filesystem probes, and no real
imports/assertions). Those were removed to avoid "fake tests" that always pass.
"""


def test_backtest_engine_importable() -> None:
    from backtest.engine.backtest_engine import BacktestEngine

    assert BacktestEngine is not None


def test_real_daily_backtest_engine_importable() -> None:
    from backtest.engine.real_daily_backtest import RealDailyBacktestEngine

    assert RealDailyBacktestEngine is not None

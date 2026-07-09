"""
文件路径：tests/unit/zcore/test_technical_indicators_and_performance_boundaries.py
文件名：test_technical_indicators_and_performance_boundaries.py
主要功能/职责：约束 zcore 技术指标接口与独立绩效统计 helper 的 object payload 类型边界。
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping

import pandas as pd
import pytest

from zcore.algorithms.performance.performance_analyzer import PerformanceAnalyzer
from zcore.kernel.interfaces.technical_indicators import ITechnicalIndicators, JsonRows


def test_technical_indicators_interface_uses_json_rows_for_configs() -> None:
    calculate_signature = inspect.signature(ITechnicalIndicators.calculate_indicators)
    batch_signature = inspect.signature(ITechnicalIndicators.calculate_batch_indicators)

    assert calculate_signature.parameters["indicators"].annotation == JsonRows
    assert batch_signature.parameters["indicators"].annotation == JsonRows


def test_performance_analyzer_accepts_object_trade_rows_without_metric_drift() -> None:
    daily_history = pd.DataFrame(
        {
            "timestamp": ["2026-01-01", "2026-01-02", "2026-01-03"],
            "total_value": [100.0, 110.0, 105.0],
        }
    )
    trade_history: list[Mapping[str, object]] = [
        {"pnl": "5.5"},
        {"pnl": -1.0},
        {"pnl": None},
    ]

    analyzer = PerformanceAnalyzer(
        daily_history=daily_history,
        trade_history=trade_history,
        initial_capital=100.0,
    )

    assert analyzer.calculate_total_return() == pytest.approx(0.05)
    assert analyzer.calculate_win_rate() == 1 / 3
    assert analyzer.run_analysis()["trade_count"] == 3

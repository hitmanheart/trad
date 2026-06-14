"""
文件路径：tests/unit/strategies/test_valuation_deviation_detector_logging.py
文件名：test_valuation_deviation_detector_logging.py
文件职责：验证 ValuationDeviationDetector 在本轮日志治理后的关键路径日志与既有行为保持稳定。
"""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from strategies.valuation_deviation_detector import ValuationDeviationDetector


def _build_valuation_data() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "pe_ratio": [10, 11, 9, 8, 7, 8, 9, 10, 11, 12, 8, 7],
            "pb_ratio": [1.5, 1.6, 1.4, 1.3, 1.2, 1.25, 1.35, 1.45, 1.55, 1.65, 1.3, 1.2],
            "ps_ratio": [2.0, 2.1, 1.9, 1.8, 1.7, 1.75, 1.85, 1.95, 2.05, 2.15, 1.8, 1.7],
            "pcf_ratio": [6, 6.2, 5.8, 5.5, 5.2, 5.4, 5.6, 5.9, 6.1, 6.4, 5.3, 5.1],
        },
        index=pd.date_range("2026-01-01", periods=12, freq="D"),
    )


def test_detect_valuation_deviation_logs_successful_analysis(
    caplog: pytest.LogCaptureFixture,
) -> None:
    detector = ValuationDeviationDetector()
    valuation_data = _build_valuation_data()

    caplog.set_level(logging.INFO)
    out = detector.detect_valuation_deviation("000001.SZ", valuation_data)

    assert out["symbol"] == "000001.SZ"
    assert "股票 000001.SZ 估值分位数计算完成" in caplog.text
    assert "股票 000001.SZ 估值偏差检测完成，偏差评分:" in caplog.text


def test_detect_valuation_deviation_logs_fund_behavior_warning_and_recovers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    detector = ValuationDeviationDetector()
    valuation_data = _build_valuation_data()
    fund_flow_data = pd.DataFrame(
        {
            "net_inflow": ["bad"],
            "total_volume": [1],
        },
        index=pd.date_range("2026-01-12", periods=1, freq="D"),
    )

    caplog.set_level(logging.WARNING)
    out = detector.detect_valuation_deviation("000001.SZ", valuation_data, fund_flow_data)

    assert out["fund_behavior"]["inflow_trend"] == "neutral"
    assert "资金行为分析失败:" in caplog.text


def test_batch_detect_deviation_logs_symbol_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    detector = ValuationDeviationDetector()

    def _raise(*args, **kwargs):
        raise ValueError("boom")

    monkeypatch.setattr(detector, "detect_valuation_deviation", _raise)
    caplog.set_level(logging.ERROR)

    out = detector.batch_detect_deviation(["000001.SZ"])

    assert out["000001.SZ"]["error"] == "boom"
    assert "股票 000001.SZ 偏差检测失败: boom" in caplog.text

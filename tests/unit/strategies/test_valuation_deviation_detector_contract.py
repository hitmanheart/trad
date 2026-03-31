"""
文件路径：tests/unit/strategies/test_valuation_deviation_detector_contract.py
文件名：test_valuation_deviation_detector_contract.py
文件职责：保护 ValuationDeviationDetector 在阶段三退役中不再隐式初始化 FundamentalAnalyzer，且估值偏差主计算语义保持不变。
"""

from __future__ import annotations

import pandas as pd

from strategies.valuation_deviation_detector import ValuationDeviationDetector


def test_valuation_deviation_detector_no_longer_bootstraps_fundamental_analyzer() -> None:
    detector = ValuationDeviationDetector()

    assert detector.fundamental_analyzer is None


def test_valuation_deviation_detector_calculates_without_fundamental_analyzer() -> None:
    detector = ValuationDeviationDetector()
    valuation_data = pd.DataFrame(
        {
            "pe_ratio": [10, 11, 9, 8, 7, 8, 9, 10, 11, 12, 8, 7],
            "pb_ratio": [1.5, 1.6, 1.4, 1.3, 1.2, 1.25, 1.35, 1.45, 1.55, 1.65, 1.3, 1.2],
            "ps_ratio": [2.0, 2.1, 1.9, 1.8, 1.7, 1.75, 1.85, 1.95, 2.05, 2.15, 1.8, 1.7],
            "pcf_ratio": [6, 6.2, 5.8, 5.5, 5.2, 5.4, 5.6, 5.9, 6.1, 6.4, 5.3, 5.1],
        },
        index=pd.date_range("2026-01-01", periods=12, freq="D"),
    )

    out = detector.detect_valuation_deviation("000001.SZ", valuation_data)

    assert out.get("symbol") == "000001.SZ"
    assert out.get("investment_suggestion", {}).get("action") in {
        "strong_buy",
        "buy",
        "hold",
        "sell",
        "strong_sell",
    }
    assert "percentile_analysis" in out

"""
Path: tests/unit/zcore/test_atr_stop_loss.py
Purpose: Regression - ATRStopLoss should compute ATR from OHLC when the `atr` column is missing.
"""

from __future__ import annotations

import pandas as pd


def test_atr_stop_loss_can_compute_atr_when_missing() -> None:
    from zcore.rules.stop_loss import ATRStopLoss

    df = pd.DataFrame(
        {
            "high": [10.0, 11.0, 12.0, 12.5],
            "low": [9.0, 9.5, 10.5, 11.0],
            "close": [9.5, 10.8, 11.2, 12.0],
        }
    )

    out = ATRStopLoss(atr_period=3, multiplier=2.0).calculate(df.copy())

    assert "atr" in out.columns
    assert "atr_stop_loss_long" in out.columns
    assert "atr_stop_loss_short" in out.columns
    assert float(out["atr"].iloc[-1]) >= 0.0

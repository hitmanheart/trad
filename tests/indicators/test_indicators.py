#!/usr/bin/env python3
"""Test basic functionality of the public indicators package exports."""

import numpy as np
import pandas as pd

from indicators import DataPreprocessing, FeatureEngineering, RiskMetrics, TechnicalIndicators
from indicators.training_utils_adapter import TechnicalIndicators as TrainingUtilsTechnicalIndicators


def test_technical_indicators() -> None:
    """Test technical indicators calculation through the top-level export."""
    data = pd.DataFrame(
        {
            "close": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
            "high": [101, 103, 102, 104, 106, 105, 107, 109, 108, 110],
            "low": [99, 101, 100, 102, 104, 103, 105, 107, 106, 108],
            "volume": [1000, 1100, 900, 1200, 1300, 1000, 1400, 1500, 1100, 1600],
        }
    )
    prices = data["close"]

    rsi = TechnicalIndicators.calculate_rsi(prices)
    macd_line, signal_line, histogram = TechnicalIndicators.calculate_macd(prices)
    upper, middle, lower = TechnicalIndicators.calculate_bollinger_bands(prices)

    assert len(rsi) == len(prices)
    assert len(macd_line) == len(prices)
    assert len(signal_line) == len(prices)
    assert len(histogram) == len(prices)
    assert len(upper) == len(prices)
    assert len(middle) == len(prices)
    assert len(lower) == len(prices)


def test_training_utils_rsi_zero_denominator_windows_are_finite() -> None:
    """Test exported training RSI uses the same safe zero-denominator semantics."""
    up = TrainingUtilsTechnicalIndicators.calculate_rsi(pd.Series([1, 2, 3, 4, 5]), window=3)
    down = TrainingUtilsTechnicalIndicators.calculate_rsi(pd.Series([5, 4, 3, 2, 1]), window=3)
    flat = TrainingUtilsTechnicalIndicators.calculate_rsi(pd.Series([5, 5, 5, 5, 5]), window=3)

    assert up.iloc[-1] == 100.0
    assert down.iloc[-1] == 0.0
    assert flat.iloc[-1] == 50.0
    assert np.isfinite(up.dropna()).all()
    assert np.isfinite(down.dropna()).all()
    assert np.isfinite(flat.dropna()).all()


def test_feature_engineering() -> None:
    """Test feature engineering through the top-level export."""
    data = pd.DataFrame(
        {"price": [100, 102, 101, 103, 105], "volume": [1000, 1100, 900, 1200, 1300]}
    )

    lag_data = FeatureEngineering.create_lag_features(data, ["price"], [1, 2])
    rolling_data = FeatureEngineering.create_rolling_features(data, ["price"], [3], ["mean", "std"])

    assert "price_lag_1" in lag_data.columns
    assert "price_lag_2" in lag_data.columns
    assert "price_rolling_3_mean" in rolling_data.columns
    assert "price_rolling_3_std" in rolling_data.columns


def test_data_preprocessing() -> None:
    """Test data preprocessing through the top-level export."""
    data = pd.DataFrame(
        {"price": [100, np.nan, 101, 103, np.nan], "volume": [1000, 1100, np.nan, 1200, 1300]}
    )

    clean_data = DataPreprocessing.handle_missing_values(data, method="forward_fill")
    normalized_data, scaler = DataPreprocessing.normalize_data(clean_data, method="standard")

    assert clean_data.isnull().sum().sum() == 0
    assert normalized_data.shape == clean_data.shape
    assert scaler is not None


def test_risk_metrics() -> None:
    """Test risk metrics through the top-level export."""
    returns = pd.Series([0.01, -0.02, 0.015, -0.01, 0.02, -0.005, 0.01])

    sharpe = RiskMetrics.calculate_sharpe_ratio(returns)
    max_dd_result = RiskMetrics.calculate_max_drawdown(returns)
    var = RiskMetrics.calculate_var(returns)
    vol = RiskMetrics.calculate_volatility(returns)

    assert isinstance(sharpe, float)
    assert isinstance(var, float)
    assert isinstance(vol, float)
    assert "max_drawdown" in max_dd_result
    assert "drawdown_duration" in max_dd_result
    assert "recovery_time" in max_dd_result


def test_risk_metrics_constant_series_are_finite() -> None:
    """Test zero-volatility ratios settle to neutral finite values."""
    returns = pd.Series([0.01, 0.01, 0.01, 0.01])
    benchmark = pd.Series([0.0, 0.0, 0.0, 0.0])

    assert RiskMetrics.calculate_sharpe_ratio(returns) == 0.0
    assert RiskMetrics.calculate_sortino_ratio(returns) == 0.0

    rolling_sharpe = RiskMetrics.calculate_rolling_sharpe_ratio(returns, window=2)
    information_ratio = RiskMetrics.calculate_information_ratio(returns, benchmark, window=2)

    assert np.isfinite(rolling_sharpe).all()
    assert np.isfinite(information_ratio).all()
    assert (rolling_sharpe == 0.0).all()
    assert (information_ratio == 0.0).all()


if __name__ == "__main__":
    test_technical_indicators()
    test_feature_engineering()
    test_data_preprocessing()
    test_risk_metrics()
    print("\nAll tests passed. Indicators module migration successful")

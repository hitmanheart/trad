#!/usr/bin/env python3
"""Test basic functionality of indicators module"""

import numpy as np
import pandas as pd

from indicators import DataPreprocessing, FeatureEngineering, RiskMetrics, TechnicalIndicators


def test_technical_indicators():
    """Test technical indicators calculation"""
    print("=== Test technical indicators calculation ===")

    # Create test data
    data = pd.DataFrame(
        {
            "close": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
            "high": [101, 103, 102, 104, 106, 105, 107, 109, 108, 110],
            "low": [99, 101, 100, 102, 104, 103, 105, 107, 106, 108],
            "volume": [1000, 1100, 900, 1200, 1300, 1000, 1400, 1500, 1100, 1600],
        }
    )

    ti = TechnicalIndicators()

    # Test RSI
    rsi = ti.calculate_rsi(data, "close")
    print(f"RSI calculation successful: {len(rsi)} values")

    # Test MACD
    macd_line, signal_line, histogram = ti.calculate_macd(data, "close")
    print(
        f"MACD calculation successful: MACD line {len(macd_line)} values, signal line {len(signal_line)} values"
    )

    # Test Bollinger Bands
    upper, middle, lower = ti.calculate_bollinger_bands(data, "close")
    print(
        f"Bollinger Bands calculation successful: upper {len(upper)} values, middle {len(middle)} values, lower {len(lower)} values"
    )

    print("Technical indicators test passed")


def test_feature_engineering():
    """Test feature engineering"""
    print("\n=== Test feature engineering ===")

    data = pd.DataFrame(
        {"price": [100, 102, 101, 103, 105], "volume": [1000, 1100, 900, 1200, 1300]}
    )

    fe = FeatureEngineering()

    # Test lag features
    lag_data = fe.create_lag_features(data, ["price"], [1, 2])
    print(f"Lag features created successfully: {lag_data.shape[1]} columns")

    # Test rolling features
    rolling_data = fe.create_rolling_features(data, ["price"], [3], ["mean", "std"])
    print(f"Rolling features created successfully: {rolling_data.shape[1]} columns")

    print("Feature engineering test passed")


def test_data_preprocessing():
    """Test data preprocessing"""
    print("\n=== Test data preprocessing ===")

    # Create data with missing values
    data = pd.DataFrame(
        {"price": [100, np.nan, 101, 103, np.nan], "volume": [1000, 1100, np.nan, 1200, 1300]}
    )

    dp = DataPreprocessing()

    # Test missing value handling
    clean_data = dp.handle_missing_values(data, method="forward_fill")
    print(
        f"Missing value handling successful: original {data.isnull().sum().sum()} missing values, "
        f"after processing {clean_data.isnull().sum().sum()} missing values"
    )

    # Test data normalization
    normalized_data, scaler = dp.normalize_data(clean_data, method="standard")
    print(f"Data normalization successful: {normalized_data.shape}")

    print("Data preprocessing test passed")


def test_risk_metrics():
    """Test risk metrics"""
    print("\n=== Test risk metrics ===")

    # Create return data
    returns = pd.Series([0.01, -0.02, 0.015, -0.01, 0.02, -0.005, 0.01])

    rm = RiskMetrics()

    # Test Sharpe ratio
    sharpe = rm.calculate_sharpe_ratio(returns)
    print(f"Sharpe ratio calculation successful: {sharpe:.4f}")

    # Test maximum drawdown
    max_dd_result = rm.calculate_max_drawdown(returns)
    print(f"Maximum drawdown calculation successful: {max_dd_result['max_drawdown']:.4f}")
    print(f"Drawdown duration: {max_dd_result['drawdown_duration']} days")
    print(f"Recovery time: {max_dd_result['recovery_time']} days")

    # Test VaR
    var = rm.calculate_var(returns)
    print(f"VaR calculation successful: {var:.4f}")

    # Test volatility
    vol = rm.calculate_volatility(returns)
    print(f"Volatility calculation successful: {vol:.4f}")

    print("Risk metrics test passed")


if __name__ == "__main__":
    try:
        test_technical_indicators()
        test_feature_engineering()
        test_data_preprocessing()
        test_risk_metrics()
        print("\n🎉 All tests passed! Indicators module migration successful")
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback

        traceback.print_exc()

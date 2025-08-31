import numpy as np
import pandas as pd
import pytest

from indicators.obv import OBV


@pytest.fixture
def sample_data():
    """Fixture to create sample data for testing."""
    data = {"close": [10, 12, 11, 13, 15, 14], "volume": [1000, 1500, 1200, 1800, 2000, 1500]}
    return pd.DataFrame(data)


def test_calculate_obv(sample_data):
    """Test the calculation of the OBV indicator."""
    # Initialize OBV indicator with a specific SMA period
    obv_indicator = OBV(sma_period=3)

    # Calculate OBV
    df = obv_indicator.calculate(sample_data)

    # Manually calculate expected OBV values
    # 1. Price change sign
    # [NaN, 1, -1, 1, 1, -1]
    # 2. OBV
    # [0, 1500, 300, 2100, 4100, 2600]
    expected_obv = [0, 1500, 300, 2100, 4100, 2600]

    # Manually calculate expected OBV_SMA values
    # SMA(3) of [0, 1500, 300, 2100, 4100, 2600]
    # [NaN, NaN, (0+1500+300)/3, (1500+300+2100)/3, (300+2100+4100)/3, (2100+4100+2600)/3]
    # [NaN, NaN, 600, 1300, 2166.666..., 2933.333...]
    expected_obv_sma = [np.nan, np.nan, 600.0, 1300.0, 6500 / 3, 8800 / 3]

    # Assert that the 'obv' column is calculated correctly
    pd.testing.assert_series_equal(df["obv"], pd.Series(expected_obv, name="obv"), check_dtype=False)

    # Assert that the 'obv_sma' column is calculated correctly
    pd.testing.assert_series_equal(
        df["obv_sma_3"], pd.Series(expected_obv_sma, name="obv_sma_3"), check_dtype=False, atol=1e-6
    )

    # Check for NaN values in the beginning of SMA
    assert pd.isna(df["obv_sma_3"].iloc[0])
    assert pd.isna(df["obv_sma_3"].iloc[1])
    assert not pd.isna(df["obv_sma_3"].iloc[2])

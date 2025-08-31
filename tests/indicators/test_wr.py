import numpy as np
import pandas as pd
import pytest

from indicators.wr import WilliamsR


@pytest.fixture
def sample_data():
    """Fixture to create sample data for testing."""
    data = {
        "high": [15, 16, 17, 16, 18, 19, 18, 17, 16, 15, 16, 17, 18, 19, 20],
        "low": [10, 11, 12, 11, 13, 14, 13, 12, 11, 10, 11, 12, 13, 14, 15],
        "close": [14, 15, 16, 15, 17, 18, 17, 16, 15, 14, 15, 16, 17, 18, 19],
    }
    return pd.DataFrame(data)


def test_calculate_wr(sample_data):
    """Test the calculation of the Williams %R indicator."""
    wr_indicator = WilliamsR(period=14)
    df = wr_indicator.calculate(sample_data)

    # Manually calculate expected WR values for the last few points
    # Period = 14, so first 13 values are NaN
    # For the 14th value (index 13):
    # Highest High (14) = 19
    # Lowest Low (14) = 10
    # Close = 18
    # WR = -100 * (19 - 18) / (19 - 10) = -100 * 1 / 9 = -11.111...
    # For the 15th value (index 14):
    # Highest High (14) = 20
    # Lowest Low (14) = 10
    # Close = 19
    # WR = -100 * (20 - 19) / (20 - 10) = -100 * 1 / 10 = -10.0

    expected_wr_13 = -100 * (19 - 18) / (19 - 10)
    expected_wr_14 = -100 * (20 - 19) / (20 - 10)

    assert pd.isna(df["wr_14"].iloc[12])
    assert not pd.isna(df["wr_14"].iloc[13])
    assert np.isclose(df["wr_14"].iloc[13], expected_wr_13)
    assert np.isclose(df["wr_14"].iloc[14], expected_wr_14)

"""测试方法"""

import pandas as pd
import pytest


@pytest.fixture
def sample_data() -> pd.DataFrame:
    data = {"close": [100, 102, 101, 103, 105, 104], "volume": [1000, 1500, 1200, 1800, 2000, 1500]}

    return pd.DataFrame(data)


def test_calculate_obv(sample_data: pd.DataFrame) -> None:
    """Test the calculation of the OBV indicator."""
    from indicators.obv import OBV

    # Initialize OBV indicator

    obv_indicator = OBV()

    # Calculate OBV

    df = obv_indicator.calculate(sample_data)

    # Manually calculate expected OBV values

    expected_obv = [0, 1500, 300, 2100, 4100, 2600]

    # Assert that the 'obv' column is calculated correctly

    pd.testing.assert_series_equal(
        df["obv"],
        pd.Series(expected_obv, name="obv"),
        check_dtype=False,
    )

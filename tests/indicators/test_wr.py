import numpy as np
import pandas as pd
import pytest

from indicators.wr import WilliamsR


@pytest.fixture
def sample_data():
    """构造用于测试的高低收数据。"""
    data = {
        "high": [15, 16, 17, 16, 18, 19, 18, 17, 16, 15, 16, 17, 18, 19, 20],
        "low": [10, 11, 12, 11, 13, 14, 13, 12, 11, 10, 11, 12, 13, 14, 15],
        "close": [14, 15, 16, 15, 17, 18, 17, 16, 15, 14, 15, 16, 17, 18, 19],
    }
    return pd.DataFrame(data)


def test_calculate_wr(sample_data):
    """验证 Williams %R 的计算逻辑与列命名。"""
    wr_indicator = WilliamsR(period=14)
    df = wr_indicator.calculate(sample_data.copy())
    # 第 1..13 行应为 NaN（min_periods=14）
    assert pd.isna(df["wr_14"].iloc[12])
    assert not pd.isna(df["wr_14"].iloc[13])
    # 手动计算末两个点（索引 13 和 14）的期望值
    # index 13: HHV=19, LLV=10, Close=18 -> -100 * (19-18)/(19-10) = -11.111...
    expected_wr_13 = -100 * (19 - 18) / (19 - 10)
    # index 14: HHV=20, LLV=10, Close=19 -> -100 * (20-19)/(20-10) = -10
    expected_wr_14 = -100 * (20 - 19) / (20 - 10)
    assert np.isclose(df["wr_14"].iloc[13], expected_wr_13, rtol=1e-6, atol=1e-6)
    assert np.isclose(df["wr_14"].iloc[14], expected_wr_14, rtol=1e-6, atol=1e-6)

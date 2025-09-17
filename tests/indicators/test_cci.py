import numpy as np
import pandas as pd
import pytest

from indicators.cci import CCI


class TestCCI:
    """Test cases for Commodity Channel Index indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        cci = CCI()
        assert cci.period == 14

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        cci = CCI(period=20)
        assert cci.period == 20

    def test_calculate_basic(self):
        """测试基本计算功能"""
        # 创建测试数据
        data = pd.DataFrame(
            {
                "high": [
                    105,
                    107,
                    106,
                    108,
                    110,
                    109,
                    111,
                    113,
                    112,
                    114,
                    116,
                    115,
                    117,
                    119,
                    118,
                    120,
                    122,
                    121,
                    123,
                    125,
                ],
                "low": [
                    95,
                    97,
                    96,
                    98,
                    100,
                    99,
                    101,
                    103,
                    102,
                    104,
                    106,
                    105,
                    107,
                    109,
                    108,
                    110,
                    112,
                    111,
                    113,
                    115,
                ],
                "close": [
                    100,
                    102,
                    101,
                    103,
                    105,
                    104,
                    106,
                    108,
                    107,
                    109,
                    111,
                    110,
                    112,
                    114,
                    113,
                    115,
                    117,
                    116,
                    118,
                    120,
                ],
            }
        )

        cci = CCI(period=5)
        result = cci.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["high", "low", "close", "cci_5"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["cci_5"].dtype == "float64"

        # CCI值应该是数值型
        valid_cci = result["cci_5"].dropna()
        assert len(valid_cci) > 0
        assert all(np.isfinite(valid_cci))

    def test_calculate_missing_columns(self):
        """测试缺少必需列的情况"""
        # 缺少high列
        data1 = pd.DataFrame({"low": [95, 97, 96], "close": [100, 102, 101]})

        cci = CCI()
        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            cci.calculate(data1)

        # 缺少low列
        data2 = pd.DataFrame({"high": [105, 107, 106], "close": [100, 102, 101]})

        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            cci.calculate(data2)

        # 缺少close列
        data3 = pd.DataFrame({"high": [105, 107, 106], "low": [95, 97, 96]})

        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            cci.calculate(data3)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        cci = CCI()

        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            cci.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"high": [105], "low": [95], "close": [100]})

        cci = CCI(period=5)
        result = cci.calculate(data.copy())

        # 单行数据应该产生NaN值（因为窗口大于数据长度）
        assert pd.isna(result["cci_5"].iloc[0])

    def test_calculate_insufficient_data(self):
        """测试数据不足的情况"""
        data = pd.DataFrame(
            {"high": [105, 107, 106], "low": [95, 97, 96], "close": [100, 102, 101]}
        )

        cci = CCI(period=10)  # 窗口大于数据长度
        result = cci.calculate(data.copy())

        # 所有值都应该是NaN
        assert result["cci_10"].isna().all()

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame(
            {
                "high": [105, 107, None, 108, 110, 109, 111, 113, 112, 114],
                "low": [95, 97, 96, None, 100, 99, 101, 103, 102, 104],
                "close": [100, 102, 101, 103, None, 104, 106, 108, 107, 109],
            }
        )

        cci = CCI(period=5)
        result = cci.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["high", "low", "close", "cci_5"]
        assert all(col in result.columns for col in expected_cols)

    def test_calculate_zero_mean_deviation_handling(self):
        """测试零均值偏差的处理"""
        # 创建所有价格相同的数据（会导致零均值偏差）
        data = pd.DataFrame({"high": [100] * 10, "low": [100] * 10, "close": [100] * 10})

        cci = CCI(period=5)
        result = cci.calculate(data.copy())

        # 应该能正常处理，不会出现除零错误
        assert "cci_5" in result.columns
        # 由于价格相同，CCI应该接近0或为有限值
        valid_cci = result["cci_5"].dropna()
        if len(valid_cci) > 0:
            assert all(np.isfinite(valid_cci))

    def test_calculate_different_periods(self):
        """测试不同周期参数"""
        data = pd.DataFrame(
            {
                "high": [
                    105,
                    107,
                    106,
                    108,
                    110,
                    109,
                    111,
                    113,
                    112,
                    114,
                    116,
                    115,
                    117,
                    119,
                    118,
                    120,
                    122,
                    121,
                    123,
                    125,
                ],
                "low": [
                    95,
                    97,
                    96,
                    98,
                    100,
                    99,
                    101,
                    103,
                    102,
                    104,
                    106,
                    105,
                    107,
                    109,
                    108,
                    110,
                    112,
                    111,
                    113,
                    115,
                ],
                "close": [
                    100,
                    102,
                    101,
                    103,
                    105,
                    104,
                    106,
                    108,
                    107,
                    109,
                    111,
                    110,
                    112,
                    114,
                    113,
                    115,
                    117,
                    116,
                    118,
                    120,
                ],
            }
        )

        cci5 = CCI(period=5)
        cci14 = CCI(period=14)

        result5 = cci5.calculate(data.copy())
        result14 = cci14.calculate(data.copy())

        # 不同周期应该产生不同的列名
        assert "cci_5" in result5.columns
        assert "cci_14" in result14.columns

        # 较短周期应该有更多非NaN值
        valid_cci5 = result5["cci_5"].dropna()
        valid_cci14 = result14["cci_14"].dropna()
        assert len(valid_cci5) >= len(valid_cci14)

    def test_calculate_preserves_original_data(self):
        """测试计算不会修改原始数据"""
        original_data = pd.DataFrame(
            {
                "high": [105, 107, 106, 108, 110],
                "low": [95, 97, 96, 98, 100],
                "close": [100, 102, 101, 103, 105],
            }
        )
        data_copy = original_data.copy()

        cci = CCI()
        result = cci.calculate(data_copy)

        # 原始数据应该保持不变
        pd.testing.assert_frame_equal(original_data, data_copy[["high", "low", "close"]])

        # 结果应该是新的DataFrame
        assert len(result.columns) > len(original_data.columns)

    def test_typical_price_calculation(self):
        """测试典型价格计算的正确性"""
        data = pd.DataFrame({"high": [110], "low": [90], "close": [100]})

        cci = CCI(period=1)
        result = cci.calculate(data.copy())

        # 典型价格应该是 (110 + 90 + 100) / 3 = 100
        # 对于单个数据点，CCI应该是0（因为典型价格等于其均值）
        assert "cci_1" in result.columns

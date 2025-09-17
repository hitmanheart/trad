import numpy as np
import pandas as pd
import pytest

from indicators.macd import MACD


class TestMACD:
    """Test cases for MACD indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        macd = MACD()
        assert macd.fast_period == 12
        assert macd.slow_period == 26
        assert macd.signal_period == 9

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        macd = MACD(fast_period=5, slow_period=10, signal_period=3)
        assert macd.fast_period == 5
        assert macd.slow_period == 10
        assert macd.signal_period == 3

    def test_calculate_basic(self):
        """测试基本计算功能"""
        # 创建测试数据
        data = pd.DataFrame(
            {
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
                    119,
                    121,
                    123,
                    122,
                    124,
                    126,
                    125,
                    127,
                    129,
                    128,
                ]
            }
        )

        macd = MACD(fast_period=5, slow_period=10, signal_period=3)
        result = macd.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["close", "dif_5_10", "dea_5_10_3", "macd_5_10_3"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["dif_5_10"].dtype == "float64"
        assert result["dea_5_10_3"].dtype == "float64"
        assert result["macd_5_10_3"].dtype == "float64"

        # MACD值应该是数值型
        assert all(np.isfinite(result["dif_5_10"]))
        assert all(np.isfinite(result["dea_5_10_3"]))
        assert all(np.isfinite(result["macd_5_10_3"]))

    def test_calculate_missing_close_column(self):
        """测试缺少close列的情况"""
        data = pd.DataFrame({"high": [100, 102, 101], "low": [98, 100, 99]})

        macd = MACD()
        with pytest.raises(ValueError, match="Data must contain a 'close' column"):
            macd.calculate(data)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        macd = MACD()

        with pytest.raises(ValueError, match="Data must contain a 'close' column"):
            macd.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"close": [100]})
        macd = MACD(fast_period=5, slow_period=10, signal_period=3)
        result = macd.calculate(data.copy())

        # 单行数据应该能计算出结果
        assert "dif_5_10" in result.columns
        assert "dea_5_10_3" in result.columns
        assert "macd_5_10_3" in result.columns

        # 值应该是有限的
        assert np.isfinite(result["dif_5_10"].iloc[0])
        assert np.isfinite(result["dea_5_10_3"].iloc[0])
        assert np.isfinite(result["macd_5_10_3"].iloc[0])

    def test_calculate_insufficient_data(self):
        """测试数据较少的情况"""
        data = pd.DataFrame({"close": [100, 101, 102]})
        macd = MACD(fast_period=5, slow_period=10, signal_period=3)
        result = macd.calculate(data.copy())

        # 即使数据较少，也应该能计算出结果
        expected_cols = ["close", "dif_5_10", "dea_5_10_3", "macd_5_10_3"]
        assert all(col in result.columns for col in expected_cols)

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame({"close": [100, 102, None, 103, 105, 104, 106, 108, 107, 109]})

        macd = MACD(fast_period=3, slow_period=5, signal_period=2)
        result = macd.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["close", "dif_3_5", "dea_3_5_2", "macd_3_5_2"]
        assert all(col in result.columns for col in expected_cols)

    def test_calculate_different_periods(self):
        """测试不同周期参数"""
        data = pd.DataFrame(
            {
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
                ]
            }
        )

        macd1 = MACD(fast_period=5, slow_period=10, signal_period=3)
        macd2 = MACD(fast_period=12, slow_period=26, signal_period=9)

        result1 = macd1.calculate(data.copy())
        result2 = macd2.calculate(data.copy())

        # 不同参数应该产生不同的列名
        assert "dif_5_10" in result1.columns
        assert "dea_5_10_3" in result1.columns
        assert "macd_5_10_3" in result1.columns

        assert "dif_12_26" in result2.columns
        assert "dea_12_26_9" in result2.columns
        assert "macd_12_26_9" in result2.columns

    def test_macd_calculation_relationship(self):
        """测试MACD计算关系的正确性"""
        data = pd.DataFrame(
            {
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
                ]
            }
        )

        macd = MACD(fast_period=5, slow_period=10, signal_period=3)
        result = macd.calculate(data.copy())

        # 验证 MACD = (DIF - DEA) * 2 的关系
        dif_values = result["dif_5_10"]
        dea_values = result["dea_5_10_3"]
        macd_values = result["macd_5_10_3"]

        expected_macd = (dif_values - dea_values) * 2

        # 使用近似相等比较（考虑浮点数精度）
        np.testing.assert_array_almost_equal(macd_values, expected_macd, decimal=10)

    def test_ema_calculation_logic(self):
        """测试EMA计算逻辑"""
        # 使用简单的递增数据测试
        data = pd.DataFrame(
            {
                "close": list(range(1, 21))  # 1到20的递增序列
            }
        )

        macd = MACD(fast_period=3, slow_period=6, signal_period=2)
        result = macd.calculate(data.copy())

        # 对于递增数据，快线EMA应该大于慢线EMA，因此DIF应该为正
        dif_values = result["dif_3_6"]

        # 跳过初始的NaN值或接近0的值
        valid_dif = dif_values.dropna()
        if len(valid_dif) > 3:  # 确保有足够的数据点
            # 对于递增序列，后期的DIF应该为正值
            assert valid_dif.iloc[-1] > 0

    def test_calculate_preserves_original_data(self):
        """测试计算不会修改原始数据"""
        original_data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})
        data_copy = original_data.copy()

        macd = MACD()
        result = macd.calculate(data_copy)

        # 原始数据应该保持不变（除了新增的列）
        pd.testing.assert_series_equal(original_data["close"], data_copy["close"])

        # 结果应该包含原始数据和新计算的列
        assert len(result.columns) > len(original_data.columns)
        assert "close" in result.columns

    def test_calculate_constant_prices(self):
        """测试价格恒定的情况"""
        data = pd.DataFrame(
            {
                "close": [100] * 20  # 恒定价格
            }
        )

        macd = MACD(fast_period=5, slow_period=10, signal_period=3)
        result = macd.calculate(data.copy())

        # 对于恒定价格，DIF应该接近0
        dif_values = result["dif_5_10"]

        # 所有DIF值应该接近0（考虑浮点数精度）
        assert all(abs(val) < 1e-10 for val in dif_values if not pd.isna(val))

    def test_calculate_with_additional_columns(self):
        """测试包含额外列的数据"""
        data = pd.DataFrame(
            {
                "open": [99, 101, 100, 102, 104],
                "high": [101, 103, 102, 104, 106],
                "low": [98, 100, 99, 101, 103],
                "close": [100, 102, 101, 103, 105],
                "volume": [1000, 1100, 1200, 1300, 1400],
            }
        )

        macd = MACD(fast_period=2, slow_period=3, signal_period=2)
        result = macd.calculate(data.copy())

        # 结果应该包含所有原始列和新计算的MACD列
        original_cols = ["open", "high", "low", "close", "volume"]
        macd_cols = ["dif_2_3", "dea_2_3_2", "macd_2_3_2"]

        assert all(col in result.columns for col in original_cols)
        assert all(col in result.columns for col in macd_cols)

    def test_parameter_validation_implicit(self):
        """测试参数的隐式验证（通过行为验证）"""
        data = pd.DataFrame({"close": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109]})

        # 测试快周期大于慢周期的情况（虽然不常见，但应该能正常工作）
        macd = MACD(fast_period=10, slow_period=5, signal_period=3)
        result = macd.calculate(data.copy())

        # 应该能正常计算，只是DIF的符号会相反
        expected_cols = ["close", "dif_10_5", "dea_10_5_3", "macd_10_5_3"]
        assert all(col in result.columns for col in expected_cols)
        assert all(np.isfinite(result["dif_10_5"]))

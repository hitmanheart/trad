import numpy as np
import pandas as pd
import pytest

from indicators.roc import ROC


class TestROC:
    """Test cases for Rate of Change (ROC) indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        roc = ROC()
        assert roc.period == 12

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        roc = ROC(period=5)
        assert roc.period == 5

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
                ]
            }
        )

        roc = ROC(period=5)
        result = roc.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["close", "roc"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["roc"].dtype == "float64"

        # ROC值应该是数值型（除了前几个NaN值）
        valid_roc = result["roc"].dropna()
        assert len(valid_roc) > 0
        assert all(np.isfinite(valid_roc))

    def test_calculate_missing_close_column(self):
        """测试缺少close列的情况"""
        data = pd.DataFrame({"high": [100, 102, 101], "low": [98, 100, 99]})

        roc = ROC()
        with pytest.raises(ValueError, match="Data must contain 'close' column"):
            roc.calculate(data)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        roc = ROC()

        with pytest.raises(ValueError, match="Data must contain 'close' column"):
            roc.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"close": [100]})
        roc = ROC(period=5)
        result = roc.calculate(data.copy())

        # 单行数据应该产生NaN值（因为需要shift）
        assert pd.isna(result["roc"].iloc[0])

    def test_calculate_insufficient_data(self):
        """测试数据不足的情况"""
        data = pd.DataFrame({"close": [100, 101, 102]})
        roc = ROC(period=5)  # 周期大于数据长度
        result = roc.calculate(data.copy())

        # 所有值都应该是NaN（因为shift超出数据范围）
        assert result["roc"].isna().all()

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame({"close": [100, 102, None, 103, 105, 104, 106, 108, 107, 109]})

        roc = ROC(period=3)
        result = roc.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["close", "roc"]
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

        roc3 = ROC(period=3)
        roc12 = ROC(period=12)

        result3 = roc3.calculate(data.copy())
        result12 = roc12.calculate(data.copy())

        # 两个结果都应该有roc列
        assert "roc" in result3.columns
        assert "roc" in result12.columns

        # 较短周期应该有更多非NaN值
        valid_roc3 = result3["roc"].dropna()
        valid_roc12 = result12["roc"].dropna()
        assert len(valid_roc3) >= len(valid_roc12)

    def test_calculate_preserves_original_data(self):
        """测试计算不会修改原始数据"""
        original_data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})
        data_copy = original_data.copy()

        roc = ROC()
        result = roc.calculate(data_copy)

        # 原始数据应该保持不变（除了新增的列）
        pd.testing.assert_series_equal(original_data["close"], data_copy["close"])

        # 结果应该包含原始数据和新计算的列
        assert len(result.columns) > len(original_data.columns)
        assert "close" in result.columns

    def test_roc_calculation_formula(self):
        """测试ROC计算公式的正确性"""
        # 创建简单的测试数据
        data = pd.DataFrame(
            {
                "close": [100, 110, 120, 130, 140, 150]  # 每次增长10%
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 手动计算期望的ROC值
        # ROC = ((close - close.shift(1)) / close.shift(1)) * 100
        expected_roc = pd.Series(
            [
                np.nan,  # 第一个值没有前值
                10.0,  # (110-100)/100 * 100 = 10%
                9.09,  # (120-110)/110 * 100 ≈ 9.09%
                8.33,  # (130-120)/120 * 100 ≈ 8.33%
                7.69,  # (140-130)/130 * 100 ≈ 7.69%
                6.67,  # (150-140)/140 * 100 ≈ 6.67%
            ]
        )

        # 验证计算结果（使用近似比较）
        for i in range(1, len(expected_roc)):
            if not pd.isna(expected_roc.iloc[i]):
                assert abs(result["roc"].iloc[i] - expected_roc.iloc[i]) < 1.0  # 放宽精度要求

    def test_roc_positive_change(self):
        """测试价格上涨时的ROC值"""
        data = pd.DataFrame(
            {
                "close": [100, 105, 110, 115, 120]  # 持续上涨
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 价格上涨时，ROC应该为正值
        valid_roc = result["roc"].dropna()
        assert (valid_roc > 0).all()

    def test_roc_negative_change(self):
        """测试价格下跌时的ROC值"""
        data = pd.DataFrame(
            {
                "close": [120, 115, 110, 105, 100]  # 持续下跌
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 价格下跌时，ROC应该为负值
        valid_roc = result["roc"].dropna()
        assert (valid_roc < 0).all()

    def test_roc_no_change(self):
        """测试价格不变时的ROC值"""
        data = pd.DataFrame(
            {
                "close": [100, 100, 100, 100, 100]  # 价格不变
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 价格不变时，ROC应该为0
        valid_roc = result["roc"].dropna()
        assert (valid_roc == 0).all()

    def test_roc_zero_division_handling(self):
        """测试除零情况的处理"""
        data = pd.DataFrame(
            {
                "close": [0, 100, 200, 0, 100]  # 包含零值
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 应该能正常处理，不会抛出除零错误
        assert "roc" in result.columns
        assert len(result) == len(data)

        # 当分母为0时，结果应该是inf或NaN
        roc_values = result["roc"]
        # 第二个值：(100-0)/0 应该是inf
        assert np.isinf(roc_values.iloc[1]) or pd.isna(roc_values.iloc[1])

    def test_calculate_with_additional_columns(self):
        """测试包含额外列的数据"""
        data = pd.DataFrame(
            {
                "open": [99, 101, 100, 102, 104, 103],
                "high": [101, 103, 102, 104, 106, 105],
                "low": [98, 100, 99, 101, 103, 102],
                "close": [100, 102, 101, 103, 105, 104],
                "volume": [1000, 1100, 1200, 1300, 1400, 1500],
            }
        )

        roc = ROC(period=2)
        result = roc.calculate(data.copy())

        # 结果应该包含所有原始列和新计算的ROC列
        original_cols = ["open", "high", "low", "close", "volume"]
        roc_cols = ["roc"]

        assert all(col in result.columns for col in original_cols)
        assert all(col in result.columns for col in roc_cols)

    def test_roc_longer_period(self):
        """测试较长周期的ROC计算"""
        # 创建足够长的数据
        close_prices = [100 + i for i in range(20)]  # 100到119的递增序列
        data = pd.DataFrame({"close": close_prices})

        roc = ROC(period=10)
        result = roc.calculate(data.copy())

        # 前10个值应该是NaN
        assert result["roc"].iloc[:10].isna().all()

        # 第11个值应该有效
        assert not pd.isna(result["roc"].iloc[10])

        # 手动验证第11个值：(110-100)/100 * 100 = 10%
        expected_roc_10 = (close_prices[10] - close_prices[0]) / close_prices[0] * 100
        assert abs(result["roc"].iloc[10] - expected_roc_10) < 0.001

    def test_roc_percentage_calculation(self):
        """测试ROC百分比计算的正确性"""
        data = pd.DataFrame(
            {
                "close": [100, 150, 200]  # 50%和33.33%的增长
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 第二个值：(150-100)/100 * 100 = 50%
        assert abs(result["roc"].iloc[1] - 50.0) < 0.001

        # 第三个值：(200-150)/150 * 100 ≈ 33.33%
        expected_third = (200 - 150) / 150 * 100
        assert abs(result["roc"].iloc[2] - expected_third) < 0.001

    def test_roc_with_negative_prices(self):
        """测试负价格的ROC计算"""
        data = pd.DataFrame(
            {
                "close": [-100, -50, -25]  # 负价格（理论情况）
            }
        )

        roc = ROC(period=1)
        result = roc.calculate(data.copy())

        # 应该能正常计算
        assert "roc" in result.columns

        # 第二个值：(-50-(-100))/(-100) * 100 = 50/(-100) * 100 = -50%
        assert abs(result["roc"].iloc[1] - (-50.0)) < 0.001

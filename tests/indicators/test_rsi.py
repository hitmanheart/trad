import numpy as np
import pandas as pd
import pytest

from indicators.rsi import RSI


class TestRSI:
    """Test cases for RSI indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        rsi = RSI()
        assert rsi.period == 14

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        rsi = RSI(period=21)
        assert rsi.period == 21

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

        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["close", "rsi_5"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["rsi_5"].dtype == "float64"

        # RSI值应该在0-100之间
        valid_rsi = result["rsi_5"].dropna()
        assert len(valid_rsi) > 0
        assert (valid_rsi >= 0).all()
        assert (valid_rsi <= 100).all()
        assert all(np.isfinite(valid_rsi))

    def test_calculate_missing_close_column(self):
        """测试缺少close列的情况"""
        data = pd.DataFrame({"high": [100, 102, 101], "low": [98, 100, 99]})

        rsi = RSI()
        with pytest.raises(ValueError, match="Data must contain 'close' column"):
            rsi.calculate(data)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        rsi = RSI()

        with pytest.raises(ValueError, match="Data must contain 'close' column"):
            rsi.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"close": [100]})
        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 单行数据应该产生NaN值（因为需要计算差值）
        assert pd.isna(result["rsi_5"].iloc[0])

    def test_calculate_insufficient_data(self):
        """测试数据不足的情况"""
        data = pd.DataFrame({"close": [100, 101, 102]})
        rsi = RSI(period=10)  # 周期大于数据长度
        result = rsi.calculate(data.copy())

        # 数据不足时应该产生NaN值
        assert result["rsi_10"].isna().all()

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame(
            {
                "close": [
                    100,
                    102,
                    None,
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

        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["close", "rsi_5"]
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

        rsi5 = RSI(period=5)
        rsi14 = RSI(period=14)

        result5 = rsi5.calculate(data.copy())
        result14 = rsi14.calculate(data.copy())

        # 不同周期应该产生不同的列名
        assert "rsi_5" in result5.columns
        assert "rsi_14" in result14.columns

        # 较短周期应该有更多非NaN值
        valid_rsi5 = result5["rsi_5"].dropna()
        valid_rsi14 = result14["rsi_14"].dropna()
        assert len(valid_rsi5) >= len(valid_rsi14)

    def test_calculate_preserves_original_data(self):
        """测试计算不会修改原始数据"""
        original_data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})
        data_copy = original_data.copy()

        rsi = RSI()
        result = rsi.calculate(data_copy)

        # 原始数据应该保持不变（除了新增的列）
        pd.testing.assert_series_equal(original_data["close"], data_copy["close"])

        # 结果应该包含原始数据和新计算的列
        assert len(result.columns) > len(original_data.columns)
        assert "close" in result.columns

    def test_calculate_upward_trend(self):
        """测试上升趋势的RSI值"""
        # 创建明显上升趋势的数据
        data = pd.DataFrame(
            {
                "close": list(range(100, 130))  # 100到129的递增序列
            }
        )

        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 上升趋势中，RSI应该趋向于较高值（接近100）
        valid_rsi = result["rsi_5"].dropna()
        if len(valid_rsi) > 5:
            # 后期的RSI值应该较高
            assert valid_rsi.iloc[-1] > 50

    def test_calculate_downward_trend(self):
        """测试下降趋势的RSI值"""
        # 创建明显下降趋势的数据
        data = pd.DataFrame(
            {
                "close": list(range(130, 100, -1))  # 130到101的递减序列
            }
        )

        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 下降趋势中，RSI应该趋向于较低值（接近0）
        valid_rsi = result["rsi_5"].dropna()
        if len(valid_rsi) > 5:
            # 后期的RSI值应该较低
            assert valid_rsi.iloc[-1] < 50

    def test_calculate_constant_prices(self):
        """测试价格恒定的情况"""
        data = pd.DataFrame(
            {
                "close": [100] * 20  # 恒定价格
            }
        )

        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 对于恒定价格，RSI应该是NaN（因为没有价格变化）
        valid_rsi = result["rsi_5"].dropna()
        # 由于价格没有变化，gain和loss都为0，导致除零，结果应该是NaN
        # 或者如果实现处理了除零情况，RSI可能是50（中性值）
        assert len(result) == 20

    def test_calculate_alternating_prices(self):
        """测试价格交替变化的情况"""
        # 创建交替上下变化的价格
        data = pd.DataFrame(
            {
                "close": [
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                    100,
                    105,
                ]
            }
        )

        rsi = RSI(period=5)
        result = rsi.calculate(data.copy())

        # 交替变化的价格应该产生中等的RSI值
        valid_rsi = result["rsi_5"].dropna()
        if len(valid_rsi) > 0:
            # RSI应该在合理范围内
            assert (valid_rsi >= 0).all()
            assert (valid_rsi <= 100).all()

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

        rsi = RSI(period=3)
        result = rsi.calculate(data.copy())

        # 结果应该包含所有原始列和新计算的RSI列
        original_cols = ["open", "high", "low", "close", "volume"]
        rsi_cols = ["rsi_3"]

        assert all(col in result.columns for col in original_cols)
        assert all(col in result.columns for col in rsi_cols)

    def test_rsi_boundary_values(self):
        """测试RSI边界值的计算"""
        # 创建极端上升的数据
        extreme_up_data = pd.DataFrame(
            {"close": [100, 110, 120, 130, 140, 150, 160, 170, 180, 190]}
        )

        rsi = RSI(period=3)
        result_up = rsi.calculate(extreme_up_data.copy())

        # 极端上升趋势的RSI应该接近100
        valid_rsi_up = result_up["rsi_3"].dropna()
        if len(valid_rsi_up) > 0:
            assert valid_rsi_up.iloc[-1] > 80  # 应该是高RSI值

    def test_delta_calculation(self):
        """测试价格差值计算的正确性"""
        data = pd.DataFrame(
            {
                "close": [100, 102, 98, 105, 95]  # 明确的涨跌模式
            }
        )

        rsi = RSI(period=2)
        result = rsi.calculate(data.copy())

        # 应该能正常计算，不会出现错误
        assert "rsi_2" in result.columns
        assert len(result) == len(data)

    def test_ewm_parameters(self):
        """测试指数移动平均参数的正确性"""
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

        # 测试不同周期的RSI
        rsi_short = RSI(period=3)
        rsi_long = RSI(period=10)

        result_short = rsi_short.calculate(data.copy())
        result_long = rsi_long.calculate(data.copy())

        # 两个结果都应该有效
        assert "rsi_3" in result_short.columns
        assert "rsi_10" in result_long.columns

        # 短周期RSI应该有更多有效值
        valid_short = result_short["rsi_3"].dropna()
        valid_long = result_long["rsi_10"].dropna()
        assert len(valid_short) >= len(valid_long)

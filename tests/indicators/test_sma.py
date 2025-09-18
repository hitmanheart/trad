import pandas as pd
import pytest

from indicators.sma import SMA


class TestSMA:
    """Test cases for SMA indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        sma = SMA()
        assert sma.period == 20

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        sma = SMA(period=10)
        assert sma.period == 10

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

        sma = SMA(period=5)
        result = sma.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["close", "sma_5"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["sma_5"].dtype == "float64"

        # SMA值应该是数值型（除了前几个NaN值）
        valid_sma = result["sma_5"].dropna()
        assert len(valid_sma) > 0
        assert valid_sma.gt(0).all()  # 价格都是正数，SMA也应该是正数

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

        sma10 = SMA(period=10)
        sma20 = SMA(period=20)

        result10 = sma10.calculate(data.copy())
        result20 = sma20.calculate(data.copy())

        # 检查列名
        assert "sma_10" in result10.columns
        assert "sma_20" in result20.columns

    def test_calculate_preserves_original_data(self):
        """测试计算不会修改原始数据"""
        original_data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})
        data_copy = original_data.copy()

        sma = SMA(period=5)
        result = sma.calculate(data_copy)

        # 原始数据应该保持不变（除了新增的列）
        pd.testing.assert_series_equal(original_data["close"], data_copy["close"])

        # 结果应该包含原始数据和新计算的列
        assert len(result.columns) > len(original_data.columns)
        assert "close" in result.columns
        assert "sma_5" in result.columns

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

        sma = SMA(period=3)
        result = sma.calculate(data.copy())

        # 结果应该包含所有原始列和新计算的SMA列
        original_cols = ["open", "high", "low", "close", "volume"]
        sma_cols = ["sma_3"]

        for col in original_cols:
            assert col in result.columns
        for col in sma_cols:
            assert col in result.columns

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        sma = SMA()

        with pytest.raises(KeyError):
            sma.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"close": [100]})
        sma = SMA(period=5)
        result = sma.calculate(data.copy())

        # 单行数据应该产生NaN值（因为周期大于数据长度）
        assert pd.isna(result["sma_5"].iloc[0])

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame({"close": [100, 102, None, 103, 105]})

        sma = SMA(period=3)
        result = sma.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["close", "sma_3"]
        assert all(col in result.columns for col in expected_cols)

    def test_talib_exception_handling(self):
        """测试talib异常处理"""
        # 测试无效的close列数据类型
        data = pd.DataFrame({"close": ["invalid", "data", "type"]})

        sma = SMA(period=3)

        # 应该抛出异常（talib无法处理非数值数据）
        with pytest.raises(ValueError):
            sma.calculate(data.copy())

    def test_column_name_generation(self):
        """测试列名生成的正确性"""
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

        # 测试不同周期的列名
        periods = [5, 10, 20]
        for period in periods:
            sma = SMA(period=period)
            result = sma.calculate(data.copy())
            expected_col = f"sma_{period}"
            assert expected_col in result.columns

    def test_calculate_data_integrity(self):
        """测试数据完整性"""
        data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})
        original_close = data["close"].copy()

        sma = SMA(period=3)
        result = sma.calculate(data.copy())

        # 原始close列应该保持不变（值相同）
        assert result["close"].equals(original_close)

        # 新增的SMA列应该存在
        assert "sma_3" in result.columns

    def test_multiple_calculations_independence(self):
        """测试多次计算的独立性"""
        data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})

        sma = SMA(period=3)

        # 进行两次计算
        result1 = sma.calculate(data.copy())
        result2 = sma.calculate(data.copy())

        # 两次结果应该相同
        pd.testing.assert_frame_equal(result1, result2)

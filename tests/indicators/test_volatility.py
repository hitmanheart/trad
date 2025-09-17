import numpy as np
import pandas as pd
import pytest

from indicators.volatility import calculate_atr, calculate_bollinger_bands


class TestCalculateATR:
    """ATR计算函数测试类"""

    def test_calculate_atr_basic_functionality(self):
        """测试ATR基本计算功能"""
        # 创建测试数据
        data = pd.DataFrame(
            {
                "high": [12, 13, 14, 15, 16, 17, 18, 19, 20, 21],
                "low": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
                "close": [11, 12, 13, 14, 15, 16, 17, 18, 19, 20],
            }
        )

        result = calculate_atr(data, period=3)

        # 验证返回类型
        assert isinstance(result, pd.Series)
        assert len(result) == len(data)

        # 前几个值应该是NaN（因为rolling window）
        assert pd.isna(result.iloc[0])
        assert pd.isna(result.iloc[1])

        # 后面的值应该不是NaN
        assert not pd.isna(result.iloc[3])

    def test_calculate_atr_default_period(self):
        """测试ATR默认周期"""
        data = pd.DataFrame(
            {
                "high": [12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27],
                "low": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25],
                "close": [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26],
            }
        )

        result = calculate_atr(data)  # 默认period=14

        # 验证前14个值是NaN
        for i in range(13):
            assert pd.isna(result.iloc[i])

        # 第14个值开始应该有值
        assert not pd.isna(result.iloc[13])

    def test_calculate_atr_custom_period(self):
        """测试ATR自定义周期"""
        data = pd.DataFrame(
            {
                "high": [12, 13, 14, 15, 16, 17, 18, 19, 20, 21],
                "low": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
                "close": [11, 12, 13, 14, 15, 16, 17, 18, 19, 20],
            }
        )

        result = calculate_atr(data, period=5)

        # 验证前5个值是NaN
        for i in range(4):
            assert pd.isna(result.iloc[i])

        # 第5个值开始应该有值
        assert not pd.isna(result.iloc[4])

    def test_calculate_atr_missing_columns(self):
        """测试缺少必要列的情况"""
        # 缺少high列
        data_no_high = pd.DataFrame({"low": [10, 11, 12, 13, 14], "close": [11, 12, 13, 14, 15]})

        with pytest.raises(KeyError):
            calculate_atr(data_no_high)

        # 缺少low列
        data_no_low = pd.DataFrame({"high": [12, 13, 14, 15, 16], "close": [11, 12, 13, 14, 15]})

        with pytest.raises(KeyError):
            calculate_atr(data_no_low)

        # 缺少close列
        data_no_close = pd.DataFrame({"high": [12, 13, 14, 15, 16], "low": [10, 11, 12, 13, 14]})

        with pytest.raises(KeyError):
            calculate_atr(data_no_close)

    def test_calculate_atr_with_gaps(self):
        """测试有跳空的数据"""
        # 创建有跳空的数据
        data = pd.DataFrame(
            {
                "high": [12, 20, 22, 15, 16],  # 第二天跳高开盘
                "low": [10, 18, 14, 13, 14],  # 第三天跳低
                "close": [11, 19, 15, 14, 15],
            }
        )

        result = calculate_atr(data, period=3)

        # 验证计算完成
        assert isinstance(result, pd.Series)
        assert len(result) == len(data)

        # 第三个值开始应该有ATR值，且应该反映跳空的影响
        assert not pd.isna(result.iloc[2])
        assert result.iloc[2] > 0

    def test_calculate_atr_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame(
            {
                "high": [12, np.nan, 14, 15, 16],
                "low": [10, 11, np.nan, 13, 14],
                "close": [11, 12, 13, np.nan, 15],
            }
        )

        result = calculate_atr(data, period=3)

        # 验证计算完成（pandas会处理NaN）
        assert isinstance(result, pd.Series)
        assert len(result) == len(data)

    def test_calculate_atr_single_period(self):
        """测试周期为1的情况"""
        data = pd.DataFrame(
            {
                "high": [12, 13, 14, 15, 16],
                "low": [10, 11, 12, 13, 14],
                "close": [11, 12, 13, 14, 15],
            }
        )

        result = calculate_atr(data, period=1)

        # 周期为1时，每个值都应该等于当期的TR值
        assert not pd.isna(result.iloc[0])
        # 第一个值应该等于high-low（因为没有前一期close）
        assert result.iloc[0] == 2  # 12 - 10


class TestCalculateBollingerBands:
    """布林带计算函数测试类"""

    def test_calculate_bollinger_bands_basic_functionality(self):
        """测试布林带基本计算功能"""
        # 创建测试数据
        data = pd.DataFrame(
            {"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25]}
        )

        result = calculate_bollinger_bands(data, period=5, std_dev=2)

        # 验证返回类型和结构
        assert isinstance(result, pd.DataFrame)
        assert len(result) == len(data)
        assert "upper" in result.columns
        assert "middle" in result.columns
        assert "lower" in result.columns

        # 验证前几个值是NaN
        for i in range(4):
            assert pd.isna(result["upper"].iloc[i])
            assert pd.isna(result["middle"].iloc[i])
            assert pd.isna(result["lower"].iloc[i])

        # 验证后面的值不是NaN
        assert not pd.isna(result["upper"].iloc[5])
        assert not pd.isna(result["middle"].iloc[5])
        assert not pd.isna(result["lower"].iloc[5])

    def test_calculate_bollinger_bands_default_params(self):
        """测试布林带默认参数"""
        data = pd.DataFrame(
            {
                "close": list(range(1, 26))  # 1到25
            }
        )

        result = calculate_bollinger_bands(data)  # 默认period=20, std_dev=2

        # 验证前20个值是NaN
        for i in range(19):
            assert pd.isna(result["middle"].iloc[i])

        # 第20个值开始应该有值
        assert not pd.isna(result["middle"].iloc[19])

    def test_calculate_bollinger_bands_custom_params(self):
        """测试布林带自定义参数"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19]})

        result = calculate_bollinger_bands(data, period=3, std_dev=1.5)

        # 验证前3个值是NaN
        for i in range(2):
            assert pd.isna(result["middle"].iloc[i])

        # 第3个值开始应该有值
        assert not pd.isna(result["middle"].iloc[2])

    def test_calculate_bollinger_bands_relationship(self):
        """测试布林带上中下轨的关系"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]})

        result = calculate_bollinger_bands(data, period=5, std_dev=2)

        # 验证上轨 > 中轨 > 下轨（在有标准差的情况下）
        for i in range(4, len(result)):
            if not pd.isna(result["upper"].iloc[i]):
                assert result["upper"].iloc[i] >= result["middle"].iloc[i]
                assert result["middle"].iloc[i] >= result["lower"].iloc[i]

    def test_calculate_bollinger_bands_missing_close_column(self):
        """测试缺少close列的情况"""
        data = pd.DataFrame({"high": [12, 13, 14, 15, 16], "low": [10, 11, 12, 13, 14]})

        with pytest.raises(KeyError):
            calculate_bollinger_bands(data)

    def test_calculate_bollinger_bands_with_constant_prices(self):
        """测试价格不变的情况"""
        data = pd.DataFrame(
            {
                "close": [100] * 10  # 价格保持不变
            }
        )

        result = calculate_bollinger_bands(data, period=5, std_dev=2)

        # 价格不变时，标准差为0，上下轨应该等于中轨
        for i in range(4, len(result)):
            assert result["upper"].iloc[i] == result["middle"].iloc[i]
            assert result["lower"].iloc[i] == result["middle"].iloc[i]
            assert result["middle"].iloc[i] == 100

    def test_calculate_bollinger_bands_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame({"close": [10, np.nan, 12, 13, np.nan, 15, 16, 17, 18, 19]})

        result = calculate_bollinger_bands(data, period=5, std_dev=2)

        # 验证计算完成（pandas会处理NaN）
        assert isinstance(result, pd.DataFrame)
        assert len(result) == len(data)
        assert "upper" in result.columns
        assert "middle" in result.columns
        assert "lower" in result.columns

    def test_calculate_bollinger_bands_zero_std_dev(self):
        """测试标准差为0的情况"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19]})

        result = calculate_bollinger_bands(data, period=5, std_dev=0)

        # 标准差为0时，上下轨应该等于中轨
        for i in range(4, len(result)):
            if not pd.isna(result["middle"].iloc[i]):
                assert result["upper"].iloc[i] == result["middle"].iloc[i]
                assert result["lower"].iloc[i] == result["middle"].iloc[i]

    def test_calculate_bollinger_bands_single_period(self):
        """测试单周期的情况"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14]})

        result = calculate_bollinger_bands(data, period=1, std_dev=2)

        # 周期为1时，中轨应该等于当期价格
        for i in range(len(result)):
            assert result["middle"].iloc[i] == data["close"].iloc[i]
            # 由于标准差为0，上下轨可能为NaN或等于中轨，这里只验证中轨
            assert not pd.isna(result["middle"].iloc[i])

    def test_calculate_bollinger_bands_large_std_dev(self):
        """测试大标准差的情况"""
        data = pd.DataFrame({"close": [10, 15, 8, 20, 5, 25, 3, 30, 1, 35]})

        result = calculate_bollinger_bands(data, period=5, std_dev=3)

        # 大标准差应该产生更宽的布林带
        for i in range(4, len(result)):
            if not pd.isna(result["upper"].iloc[i]):
                band_width = result["upper"].iloc[i] - result["lower"].iloc[i]
                assert band_width > 0

    def test_calculate_bollinger_bands_insufficient_data(self):
        """测试数据不足的情况"""
        data = pd.DataFrame(
            {
                "close": [10, 11]  # 只有2个数据点
            }
        )

        result = calculate_bollinger_bands(data, period=5, std_dev=2)

        # 数据不足时，所有值都应该是NaN
        assert pd.isna(result["upper"].iloc[0])
        assert pd.isna(result["middle"].iloc[0])
        assert pd.isna(result["lower"].iloc[0])
        assert pd.isna(result["upper"].iloc[1])
        assert pd.isna(result["middle"].iloc[1])
        assert pd.isna(result["lower"].iloc[1])

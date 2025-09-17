"""测试ATR指标模块"""

from unittest.mock import patch

import pandas as pd
import pytest

from indicators.atr import ATR
from indicators.base import BaseIndicator


class TestATR:
    """测试ATR指标类"""

    def test_inheritance(self):
        """测试ATR继承自BaseIndicator"""
        atr = ATR()
        assert isinstance(atr, BaseIndicator)

    def test_init_default_period(self):
        """测试默认周期初始化"""
        atr = ATR()
        assert atr.period == 14

    def test_init_custom_period(self):
        """测试自定义周期初始化"""
        period = 20
        atr = ATR(period=period)
        assert atr.period == period

    def test_init_with_kwargs(self):
        """测试带额外参数的初始化"""
        atr = ATR(period=10, custom_param="test_value")
        assert atr.period == 10
        assert atr.custom_param == "test_value"

    def test_calculate_basic(self):
        """测试基本ATR计算"""
        # 创建测试数据
        data = pd.DataFrame(
            {
                "high": [10.5, 11.0, 10.8, 11.2, 10.9],
                "low": [10.0, 10.3, 10.2, 10.5, 10.1],
                "close": [10.2, 10.8, 10.5, 10.9, 10.3],
            }
        )

        atr = ATR(period=3)
        result = atr.calculate(data)

        # 验证结果结构
        assert isinstance(result, pd.DataFrame)
        assert "atr" in result.columns
        assert len(result) == len(data)

        # 验证原始列保持不变
        pd.testing.assert_series_equal(result["high"], data["high"])
        pd.testing.assert_series_equal(result["low"], data["low"])
        pd.testing.assert_series_equal(result["close"], data["close"])

    def test_calculate_missing_columns(self):
        """测试缺少必需列时抛出异常"""
        atr = ATR()

        # 测试缺少high列
        data_no_high = pd.DataFrame({"low": [10.0, 10.3, 10.2], "close": [10.2, 10.8, 10.5]})
        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            atr.calculate(data_no_high)

        # 测试缺少low列
        data_no_low = pd.DataFrame({"high": [10.5, 11.0, 10.8], "close": [10.2, 10.8, 10.5]})
        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            atr.calculate(data_no_low)

        # 测试缺少close列
        data_no_close = pd.DataFrame({"high": [10.5, 11.0, 10.8], "low": [10.0, 10.3, 10.2]})
        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            atr.calculate(data_no_close)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        atr = ATR()
        data = pd.DataFrame(columns=["high", "low", "close"])

        result = atr.calculate(data)
        assert isinstance(result, pd.DataFrame)
        assert "atr" in result.columns
        assert len(result) == 0

    def test_calculate_single_row(self):
        """测试单行数据"""
        atr = ATR(period=1)
        data = pd.DataFrame({"high": [10.5], "low": [10.0], "close": [10.2]})

        result = atr.calculate(data)
        assert isinstance(result, pd.DataFrame)
        assert "atr" in result.columns
        assert len(result) == 1
        # 第一行ATR应该等于high-low（因为没有前一个close）
        assert result["atr"].iloc[0] == 0.5

    def test_calculate_true_range_calculation(self):
        """测试真实波幅计算的正确性"""
        # 构造特定数据来验证TR计算
        data = pd.DataFrame(
            {
                "high": [12.0, 13.0, 11.5, 12.5],
                "low": [11.0, 11.5, 10.0, 11.0],
                "close": [11.5, 12.0, 10.5, 12.0],
            }
        )

        atr = ATR(period=2)
        result = atr.calculate(data)

        # 手动计算验证
        # 第一行: TR = high - low = 12.0 - 11.0 = 1.0
        # 第二行: TR = max(13.0-11.5, |13.0-11.5|, |11.5-11.5|) = max(1.5, 1.5, 0) = 1.5
        # 第三行: TR = max(11.5-10.0, |11.5-12.0|, |10.0-12.0|) = max(1.5, 0.5, 2.0) = 2.0
        # 第四行: TR = max(12.5-11.0, |12.5-10.5|, |11.0-10.5|) = max(1.5, 2.0, 0.5) = 2.0

        # ATR(2)第二行 = (1.0 + 1.5) / 2 = 1.25
        # ATR(2)第三行 = (1.5 + 2.0) / 2 = 1.75
        # ATR(2)第四行 = (2.0 + 2.0) / 2 = 2.0

        assert pd.isna(result["atr"].iloc[0])  # 第一行没有足够数据计算ATR(2)
        assert abs(result["atr"].iloc[1] - 1.25) < 0.001
        assert abs(result["atr"].iloc[2] - 1.75) < 0.001
        assert abs(result["atr"].iloc[3] - 2.0) < 0.001

    def test_calculate_different_periods(self):
        """测试不同周期的ATR计算"""
        data = pd.DataFrame(
            {
                "high": [10.5, 11.0, 10.8, 11.2, 10.9, 11.1, 10.7],
                "low": [10.0, 10.3, 10.2, 10.5, 10.1, 10.4, 10.0],
                "close": [10.2, 10.8, 10.5, 10.9, 10.3, 10.8, 10.2],
            }
        )

        # 测试不同周期
        for period in [3, 5, 7]:
            atr = ATR(period=period)
            result = atr.calculate(data)

            assert "atr" in result.columns
            # 前period-1行应该是NaN
            assert pd.isna(result["atr"].iloc[: period - 1]).all()
            # 从第period行开始应该有值
            if len(data) >= period:
                assert not pd.isna(result["atr"].iloc[period - 1])

    def test_calculate_with_additional_columns(self):
        """测试包含额外列的数据"""
        data = pd.DataFrame(
            {
                "open": [10.1, 10.7, 10.4, 10.8, 10.2],
                "high": [10.5, 11.0, 10.8, 11.2, 10.9],
                "low": [10.0, 10.3, 10.2, 10.5, 10.1],
                "close": [10.2, 10.8, 10.5, 10.9, 10.3],
                "volume": [1000, 1200, 800, 1500, 900],
            }
        )

        atr = ATR(period=3)
        result = atr.calculate(data)

        # 验证所有原始列都保留
        for col in data.columns:
            assert col in result.columns
            pd.testing.assert_series_equal(result[col], data[col])

        # 验证添加了ATR列
        assert "atr" in result.columns

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame(
            {
                "high": [10.5, float("nan"), 10.8, 11.2, 10.9],
                "low": [10.0, 10.3, float("nan"), 10.5, 10.1],
                "close": [10.2, 10.8, 10.5, float("nan"), 10.3],
            }
        )

        atr = ATR(period=3)
        result = atr.calculate(data)

        # 应该能处理NaN值而不抛出异常
        assert isinstance(result, pd.DataFrame)
        assert "atr" in result.columns

    @patch("indicators.atr.logging")
    def test_logging_info_calls(self, mock_logging):
        """测试日志记录调用"""
        data = pd.DataFrame(
            {"high": [10.5, 11.0, 10.8], "low": [10.0, 10.3, 10.2], "close": [10.2, 10.8, 10.5]}
        )

        atr = ATR(period=2)
        result = atr.calculate(data)

        # 验证日志调用
        assert mock_logging.info.call_count == 2

        # 验证第一个日志调用（计算开始）
        first_call_args = mock_logging.info.call_args_list[0][0][0]
        assert "ATR: Calculating with period 2" in first_call_args
        assert "In columns:" in first_call_args

        # 验证第二个日志调用（计算完成）
        second_call_args = mock_logging.info.call_args_list[1][0][0]
        assert "ATR: Calculation complete" in second_call_args
        assert "Out columns:" in second_call_args

    def test_calculate_preserves_dataframe_copy(self):
        """测试计算不修改原始DataFrame"""
        original_data = pd.DataFrame(
            {"high": [10.5, 11.0, 10.8], "low": [10.0, 10.3, 10.2], "close": [10.2, 10.8, 10.5]}
        )

        # 创建副本用于比较
        data_copy = original_data.copy()

        atr = ATR(period=2)
        result = atr.calculate(original_data)

        # 验证原始数据未被修改
        pd.testing.assert_frame_equal(original_data, data_copy)

        # 验证结果是新的DataFrame
        assert result is not original_data

    def test_calculate_large_dataset(self):
        """测试大数据集的性能和正确性"""
        import numpy as np

        # 创建大数据集
        n = 10000
        np.random.seed(42)

        data = pd.DataFrame(
            {
                "high": np.random.uniform(100, 110, n),
                "low": np.random.uniform(90, 100, n),
                "close": np.random.uniform(95, 105, n),
            }
        )

        atr = ATR(period=14)
        result = atr.calculate(data)

        # 验证结果
        assert isinstance(result, pd.DataFrame)
        assert len(result) == n
        assert "atr" in result.columns

        # 验证ATR值都是正数（除了NaN）
        atr_values = result["atr"].dropna()
        assert (atr_values >= 0).all()

    def test_edge_case_zero_volatility(self):
        """测试零波动率的边界情况"""
        # 所有价格相同的情况
        data = pd.DataFrame(
            {
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
            }
        )

        atr = ATR(period=2)
        result = atr.calculate(data)

        # ATR应该为0（除了第一行的NaN）
        atr_values = result["atr"].dropna()
        assert (atr_values == 0.0).all()

    def test_edge_case_extreme_volatility(self):
        """测试极端波动率的边界情况"""
        data = pd.DataFrame(
            {
                "high": [100.0, 200.0, 50.0, 150.0],
                "low": [50.0, 100.0, 25.0, 75.0],
                "close": [75.0, 150.0, 37.5, 112.5],
            }
        )

        atr = ATR(period=2)
        result = atr.calculate(data)

        # 验证能处理极端波动
        assert isinstance(result, pd.DataFrame)
        assert "atr" in result.columns

        # ATR值应该都是有限的正数
        atr_values = result["atr"].dropna()
        assert (atr_values > 0).all()
        assert (atr_values < float("inf")).all()

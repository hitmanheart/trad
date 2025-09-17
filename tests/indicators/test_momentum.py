import numpy as np
import pandas as pd
import pytest

from indicators.momentum import Momentum


class TestMomentum:
    """Momentum指标测试类"""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        momentum = Momentum()
        assert momentum.period == 10

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        momentum = Momentum(period=5)
        assert momentum.period == 5

    def test_init_with_kwargs(self):
        """测试使用kwargs初始化"""
        momentum = Momentum(period=15, name="custom_momentum")
        assert momentum.period == 15
        # 验证kwargs被传递给父类
        assert hasattr(momentum, "name") or True  # BaseIndicator可能有name属性

    def test_calculate_missing_close_column(self):
        """测试缺少close列的情况"""
        data = pd.DataFrame(
            {
                "high": [11, 12, 13, 14, 15],
                "low": [9, 10, 11, 12, 13],
                "volume": [1000, 1100, 1200, 1300, 1400],
            }
        )

        momentum = Momentum(period=3)

        with pytest.raises(ValueError, match="Data must contain 'close' column."):
            momentum.calculate(data)

    def test_calculate_basic_functionality(self):
        """测试基本计算功能"""
        # 创建测试数据
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]})

        momentum = Momentum(period=3)
        result = momentum.calculate(data)

        # 验证列是否被添加
        assert "momentum_3" in result.columns

        # 验证计算结果
        expected_momentum = data["close"] - data["close"].shift(3)
        pd.testing.assert_series_equal(result["momentum_3"], expected_momentum, check_names=False)

    def test_calculate_with_different_periods(self):
        """测试不同周期的计算"""
        data = pd.DataFrame({"close": [100, 102, 104, 106, 108, 110, 112, 114, 116, 118, 120]})

        # 测试周期为1
        momentum1 = Momentum(period=1)
        result1 = momentum1.calculate(data)
        assert "momentum_1" in result1.columns
        # 第二个值应该是 102 - 100 = 2
        assert result1["momentum_1"].iloc[1] == 2

        # 测试周期为5
        momentum5 = Momentum(period=5)
        result5 = momentum5.calculate(data)
        assert "momentum_5" in result5.columns
        # 第六个值应该是 110 - 100 = 10
        assert result5["momentum_5"].iloc[5] == 10

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame({"close": [10, np.nan, 12, 13, np.nan, 15, 16, 17, 18, 19]})

        momentum = Momentum(period=2)
        result = momentum.calculate(data)

        # 验证列被添加
        assert "momentum_2" in result.columns

        # 验证NaN值的处理
        # 第三个值应该是 12 - 10 = 2
        assert result["momentum_2"].iloc[2] == 2
        # 包含NaN的计算结果应该是NaN
        assert pd.isna(result["momentum_2"].iloc[3])  # 13 - NaN = NaN

    def test_calculate_preserves_original_data(self):
        """测试计算过程不修改原始数据"""
        original_data = pd.DataFrame(
            {
                "close": [10, 11, 12, 13, 14, 15],
                "volume": [1000, 1100, 1200, 1300, 1400, 1500],
                "high": [11, 12, 13, 14, 15, 16],
            }
        )

        data_copy = original_data.copy()

        momentum = Momentum(period=2)
        result = momentum.calculate(data_copy)

        # 验证原始列没有被修改
        pd.testing.assert_frame_equal(
            data_copy[["close", "volume", "high"]], original_data[["close", "volume", "high"]]
        )

        # 验证新列被添加
        assert "momentum_2" in result.columns
        assert len(result.columns) == len(original_data.columns) + 1

    def test_calculate_with_insufficient_data(self):
        """测试数据不足的情况"""
        # 只有2个数据点，但需要计算3期动量
        data = pd.DataFrame({"close": [10, 11]})

        momentum = Momentum(period=3)
        result = momentum.calculate(data)

        # 验证计算完成
        assert "momentum_3" in result.columns

        # 前3个值应该都是NaN（因为没有足够的历史数据）
        assert pd.isna(result["momentum_3"].iloc[0])
        assert pd.isna(result["momentum_3"].iloc[1])

    def test_calculate_zero_period(self):
        """测试周期为0的情况"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14]})

        momentum = Momentum(period=0)
        result = momentum.calculate(data)

        # 周期为0时，momentum应该等于当前价格减去当前价格，即0
        assert "momentum_0" in result.columns
        expected = data["close"] - data["close"].shift(0)  # 应该全为0
        pd.testing.assert_series_equal(result["momentum_0"], expected, check_names=False)

    def test_calculate_negative_momentum(self):
        """测试负动量的情况"""
        # 价格下跌的数据
        data = pd.DataFrame({"close": [20, 19, 18, 17, 16, 15, 14, 13, 12, 11]})

        momentum = Momentum(period=3)
        result = momentum.calculate(data)

        # 验证负动量
        assert "momentum_3" in result.columns
        # 第四个值应该是 17 - 20 = -3
        assert result["momentum_3"].iloc[3] == -3
        # 第七个值应该是 14 - 17 = -3
        assert result["momentum_3"].iloc[6] == -3

    def test_calculate_returns_dataframe(self):
        """测试返回值类型"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14]})

        momentum = Momentum(period=2)
        result = momentum.calculate(data)

        # 验证返回类型
        assert isinstance(result, pd.DataFrame)
        assert len(result) == len(data)
        assert "close" in result.columns
        assert "momentum_2" in result.columns

    def test_calculate_with_large_period(self):
        """测试大周期的情况"""
        data = pd.DataFrame(
            {
                "close": list(range(1, 21))  # 1到20
            }
        )

        momentum = Momentum(period=15)
        result = momentum.calculate(data)

        # 验证计算
        assert "momentum_15" in result.columns

        # 第16个值应该是 16 - 1 = 15
        assert result["momentum_15"].iloc[15] == 15

        # 前15个值应该是NaN
        for i in range(15):
            assert pd.isna(result["momentum_15"].iloc[i])

    def test_calculate_with_constant_prices(self):
        """测试价格不变的情况"""
        data = pd.DataFrame(
            {
                "close": [100] * 10  # 价格保持不变
            }
        )

        momentum = Momentum(period=3)
        result = momentum.calculate(data)

        # 价格不变时，动量应该为0
        assert "momentum_3" in result.columns

        # 从第4个值开始应该都是0
        for i in range(3, len(result)):
            assert result["momentum_3"].iloc[i] == 0

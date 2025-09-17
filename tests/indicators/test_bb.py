import pandas as pd
import pytest

from indicators.bb import BB


class TestBB:
    """Test cases for Bollinger Bands indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        bb = BB()
        assert bb.window == 20
        assert bb.num_std == 2

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        bb = BB(window=10, num_std=1.5)
        assert bb.window == 10
        assert bb.num_std == 1.5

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
                    110,
                    108,
                    111,
                    113,
                    112,
                    114,
                    116,
                    115,
                    117,
                    119,
                    118,
                ]
            }
        )

        bb = BB(window=5, num_std=2)
        result = bb.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["close", "bb_upper_5_2", "bb_middle_5_2", "bb_lower_5_2"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["bb_upper_5_2"].dtype == "float64"
        assert result["bb_middle_5_2"].dtype == "float64"
        assert result["bb_lower_5_2"].dtype == "float64"

        # 检查布林带关系：上轨 > 中轨 > 下轨
        valid_data = result.dropna()
        assert (valid_data["bb_upper_5_2"] >= valid_data["bb_middle_5_2"]).all()
        assert (valid_data["bb_middle_5_2"] >= valid_data["bb_lower_5_2"]).all()

    def test_calculate_missing_close_column(self):
        """测试缺少close列的情况"""
        data = pd.DataFrame({"high": [100, 102, 101], "low": [98, 100, 99]})

        bb = BB()
        with pytest.raises(ValueError, match="Data must contain 'close' column"):
            bb.calculate(data)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        bb = BB()

        with pytest.raises(ValueError, match="Data must contain 'close' column"):
            bb.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"close": [100]})
        bb = BB(window=5)
        result = bb.calculate(data.copy())

        # 单行数据应该产生NaN值（因为窗口大于数据长度）
        assert pd.isna(result["bb_upper_5_2"].iloc[0])
        assert pd.isna(result["bb_middle_5_2"].iloc[0])
        assert pd.isna(result["bb_lower_5_2"].iloc[0])

    def test_calculate_insufficient_data(self):
        """测试数据不足的情况"""
        data = pd.DataFrame({"close": [100, 101, 102]})
        bb = BB(window=10)  # 窗口大于数据长度
        result = bb.calculate(data.copy())

        # 所有值都应该是NaN
        assert result["bb_upper_10_2"].isna().all()
        assert result["bb_middle_10_2"].isna().all()
        assert result["bb_lower_10_2"].isna().all()

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame({"close": [100, 102, None, 103, 105, 104, 106, 108, 107, 109]})

        bb = BB(window=5)
        result = bb.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["close", "bb_upper_5_2", "bb_middle_5_2", "bb_lower_5_2"]
        assert all(col in result.columns for col in expected_cols)

    def test_calculate_different_std_values(self):
        """测试不同标准差倍数"""
        data = pd.DataFrame({"close": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109]})

        bb1 = BB(window=5, num_std=1)
        bb2 = BB(window=5, num_std=2)

        result1 = bb1.calculate(data.copy())
        result2 = bb2.calculate(data.copy())

        # 标准差倍数越大，上下轨距离中轨越远
        valid_idx = ~result1["bb_middle_5_1"].isna()
        if valid_idx.any():
            upper_diff1 = (
                result1.loc[valid_idx, "bb_upper_5_1"] - result1.loc[valid_idx, "bb_middle_5_1"]
            )
            upper_diff2 = (
                result2.loc[valid_idx, "bb_upper_5_2"] - result2.loc[valid_idx, "bb_middle_5_2"]
            )
            assert (upper_diff2 >= upper_diff1).all()

    def test_calculate_preserves_original_data(self):
        """测试计算不会修改原始数据"""
        original_data = pd.DataFrame({"close": [100, 102, 101, 103, 105]})
        data_copy = original_data.copy()

        bb = BB()
        bb.calculate(data_copy)

        # 原始数据应该保持不变
        pd.testing.assert_frame_equal(original_data, data_copy[["close"]])

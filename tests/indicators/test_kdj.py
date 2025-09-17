import numpy as np
import pandas as pd
import pytest

from indicators.kdj import KDJ


class TestKDJ:
    """Test cases for KDJ indicator."""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        kdj = KDJ()
        assert kdj.n == 9
        assert kdj.m1 == 3
        assert kdj.m2 == 3
        assert kdj.name == "kdj"

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        kdj = KDJ(n=14, m1=5, m2=5)
        assert kdj.n == 14
        assert kdj.m1 == 5
        assert kdj.m2 == 5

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

        kdj = KDJ(n=5, m1=3, m2=3)
        result = kdj.calculate(data.copy())

        # 检查返回的列
        expected_cols = ["KDJ_K_5_3", "KDJ_D_5_3", "KDJ_J_5"]
        assert all(col in result.columns for col in expected_cols)

        # 检查数据类型
        assert result["KDJ_K_5_3"].dtype == "float64"
        assert result["KDJ_D_5_3"].dtype == "float64"
        assert result["KDJ_J_5"].dtype == "float64"

        # KDJ值应该是数值型
        assert all(np.isfinite(result["KDJ_K_5_3"]))
        assert all(np.isfinite(result["KDJ_D_5_3"]))
        assert all(np.isfinite(result["KDJ_J_5"]))

        # K和D值通常在0-100之间（但J值可能超出这个范围）
        assert (result["KDJ_K_5_3"] >= 0).all()
        assert (result["KDJ_K_5_3"] <= 100).all()
        assert (result["KDJ_D_5_3"] >= 0).all()
        assert (result["KDJ_D_5_3"] <= 100).all()

    def test_calculate_missing_columns(self):
        """测试缺少必需列的情况"""
        # 缺少high列
        data1 = pd.DataFrame({"low": [95, 97, 96], "close": [100, 102, 101]})

        kdj = KDJ()
        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            kdj.calculate(data1)

        # 缺少low列
        data2 = pd.DataFrame({"high": [105, 107, 106], "close": [100, 102, 101]})

        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            kdj.calculate(data2)

        # 缺少close列
        data3 = pd.DataFrame({"high": [105, 107, 106], "low": [95, 97, 96]})

        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            kdj.calculate(data3)

    def test_calculate_empty_dataframe(self):
        """测试空DataFrame"""
        data = pd.DataFrame()
        kdj = KDJ()

        with pytest.raises(
            ValueError, match="Data must contain 'high', 'low', and 'close' columns"
        ):
            kdj.calculate(data)

    def test_calculate_single_row(self):
        """测试单行数据"""
        data = pd.DataFrame({"high": [105], "low": [95], "close": [100]})

        kdj = KDJ(n=5)
        result = kdj.calculate(data.copy())

        # 单行数据应该能计算出结果（使用min_periods=1）
        assert "KDJ_K_5_3" in result.columns
        assert "KDJ_D_5_3" in result.columns
        assert "KDJ_J_5" in result.columns

        # 值应该是有限的
        assert np.isfinite(result["KDJ_K_5_3"].iloc[0])
        assert np.isfinite(result["KDJ_D_5_3"].iloc[0])
        assert np.isfinite(result["KDJ_J_5"].iloc[0])

    def test_calculate_with_nan_values(self):
        """测试包含NaN值的数据"""
        data = pd.DataFrame(
            {
                "high": [105, 107, None, 108, 110, 109, 111, 113, 112, 114],
                "low": [95, 97, 96, None, 100, 99, 101, 103, 102, 104],
                "close": [100, 102, 101, 103, None, 104, 106, 108, 107, 109],
            }
        )

        kdj = KDJ(n=5)
        result = kdj.calculate(data.copy())

        # 检查结果包含预期的列
        expected_cols = ["KDJ_K_5_3", "KDJ_D_5_3", "KDJ_J_5"]
        assert all(col in result.columns for col in expected_cols)

    def test_calculate_same_high_low(self):
        """测试高低价相同的情况（避免除零错误）"""
        data = pd.DataFrame(
            {
                "high": [100, 100, 100, 100, 100],
                "low": [100, 100, 100, 100, 100],
                "close": [100, 100, 100, 100, 100],
            }
        )

        kdj = KDJ(n=3)
        result = kdj.calculate(data.copy())

        # 应该能正常处理，不会出现除零错误
        expected_cols = ["KDJ_K_3_3", "KDJ_D_3_3", "KDJ_J_3"]
        assert all(col in result.columns for col in expected_cols)

        # 当高低价相同时，RSV应该为0，K、D、J也应该为0
        assert (result["KDJ_K_3_3"] == 0).all()
        assert (result["KDJ_D_3_3"] == 0).all()
        assert (result["KDJ_J_3"] == 0).all()

    def test_calculate_different_parameters(self):
        """测试不同参数组合"""
        data = pd.DataFrame(
            {
                "high": [105, 107, 106, 108, 110, 109, 111, 113, 112, 114],
                "low": [95, 97, 96, 98, 100, 99, 101, 103, 102, 104],
                "close": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
            }
        )

        kdj1 = KDJ(n=5, m1=3, m2=3)
        kdj2 = KDJ(n=9, m1=5, m2=5)

        result1 = kdj1.calculate(data.copy())
        result2 = kdj2.calculate(data.copy())

        # 不同参数应该产生不同的列名
        assert "KDJ_K_5_3" in result1.columns
        assert "KDJ_D_5_3" in result1.columns
        assert "KDJ_J_5" in result1.columns

        assert "KDJ_K_9_5" in result2.columns
        assert "KDJ_D_9_5" in result2.columns
        assert "KDJ_J_9" in result2.columns

    def test_kdj_relationship(self):
        """测试KDJ之间的数学关系：J = 3K - 2D"""
        data = pd.DataFrame(
            {
                "high": [105, 107, 106, 108, 110, 109, 111, 113, 112, 114],
                "low": [95, 97, 96, 98, 100, 99, 101, 103, 102, 104],
                "close": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
            }
        )

        kdj = KDJ(n=5, m1=3, m2=3)
        result = kdj.calculate(data.copy())

        # 验证 J = 3K - 2D 的关系
        k_values = result["KDJ_K_5_3"]
        d_values = result["KDJ_D_5_3"]
        j_values = result["KDJ_J_5"]

        expected_j = 3 * k_values - 2 * d_values

        # 使用近似相等比较（考虑浮点数精度）
        np.testing.assert_array_almost_equal(j_values, expected_j, decimal=10)

    def test_calculate_returns_dataframe_only(self):
        """测试返回值只包含KDJ列，不包含原始数据"""
        data = pd.DataFrame(
            {
                "high": [105, 107, 106, 108, 110],
                "low": [95, 97, 96, 98, 100],
                "close": [100, 102, 101, 103, 105],
                "volume": [1000, 1100, 1200, 1300, 1400],  # 额外列
            }
        )

        kdj = KDJ(n=3)
        result = kdj.calculate(data.copy())

        # 结果应该只包含KDJ列，不包含原始数据列
        expected_cols = ["KDJ_K_3_3", "KDJ_D_3_3", "KDJ_J_3"]
        assert list(result.columns) == expected_cols
        assert len(result) == len(data)

    def test_rsv_calculation_edge_cases(self):
        """测试RSV计算的边界情况"""
        # 测试close等于最低价的情况
        data1 = pd.DataFrame(
            {
                "high": [110, 115, 120],
                "low": [100, 105, 110],
                "close": [100, 105, 110],  # close等于low
            }
        )

        kdj = KDJ(n=3)
        result1 = kdj.calculate(data1.copy())

        # RSV应该为0，因此K、D也应该接近0
        assert result1["KDJ_K_3_3"].iloc[0] == 0

        # 测试close等于最高价的情况
        data2 = pd.DataFrame(
            {
                "high": [110, 115, 120],
                "low": [100, 105, 110],
                "close": [110, 115, 120],  # close等于high
            }
        )

        result2 = kdj.calculate(data2.copy())

        # RSV应该为100，因此K、D也应该接近100
        assert result2["KDJ_K_3_3"].iloc[0] == 100

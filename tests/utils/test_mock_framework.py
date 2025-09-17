"""测试模拟框架单元测试

测试MockDataGenerator、MockTalibFunctions、MockPatchManager等类的功能。
"""

from unittest.mock import MagicMock

import numpy as np
import pandas as pd

from tests.utils.mock_framework import (
    MockDataGenerator,
    MockPatchManager,
    MockTalibFunctions,
    create_standard_test_environment,
)


class TestMockDataGenerator:
    """MockDataGenerator类的单元测试"""

    def test_generate_stock_data_default(self):
        """测试默认参数生成股票数据"""
        data = MockDataGenerator.generate_stock_data()

        # 验证数据结构
        assert isinstance(data, pd.DataFrame)
        assert len(data) > 0
        assert all(col in data.columns for col in ["open", "high", "low", "close", "volume"])

        # 验证OHLC逻辑
        for _, row in data.iterrows():
            assert row["high"] >= max(row["open"], row["close"])
            assert row["low"] <= min(row["open"], row["close"])
            assert row["volume"] > 0

    def test_generate_stock_data_custom_params(self):
        """测试自定义参数生成股票数据"""
        start_date = "2023-01-01"
        end_date = "2023-01-10"
        seed = 123

        data = MockDataGenerator.generate_stock_data(
            start_date=start_date, end_date=end_date, seed=seed
        )

        # 验证日期范围
        expected_days = (pd.Timestamp(end_date) - pd.Timestamp(start_date)).days + 1
        assert len(data) == expected_days

        # 验证价格数据存在且合理
        assert data["close"].mean() > 0
        assert not data["close"].isna().any()

    def test_generate_stock_data_reproducible(self):
        """测试数据生成的可重现性"""
        seed = 42
        data1 = MockDataGenerator.generate_stock_data(seed=seed)
        data2 = MockDataGenerator.generate_stock_data(seed=seed)

        # 相同种子应该生成相同数据
        pd.testing.assert_frame_equal(data1, data2)

    def test_generate_technical_indicators(self):
        """测试技术指标生成"""
        data = MockDataGenerator.generate_stock_data()
        indicators_df = MockDataGenerator.generate_technical_indicators(data)

        # 验证指标结构 - 返回的是DataFrame而不是字典
        assert isinstance(indicators_df, pd.DataFrame)
        expected_indicators = ["ma_5", "ma_20", "rsi", "macd", "macd_signal", "macd_hist"]

        for indicator in expected_indicators:
            assert indicator in indicators_df.columns
            assert len(indicators_df[indicator]) == len(data)
            assert isinstance(indicators_df[indicator], pd.Series)


class TestMockTalibFunctions:
    """MockTalibFunctions类的单元测试"""

    def test_sma_function(self):
        """测试SMA模拟函数"""
        data = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        period = 3

        result = MockTalibFunctions.mock_sma(data, timeperiod=period)

        # 验证结果长度与输入相同
        assert len(result) == len(data)

        # 验证前几个值为NaN（不足周期）
        assert np.isnan(result[: period - 1]).all()

        # 验证有效值
        assert not np.isnan(result[period - 1 :]).any()

    def test_rsi_function(self):
        """测试RSI模拟函数"""
        data = np.array([44, 44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.85, 46.08, 45.89])
        period = 5

        result = MockTalibFunctions.mock_rsi(data, timeperiod=period)

        # 验证结果长度与输入相同
        assert len(result) == len(data)

        # 验证RSI值在0-100范围内（忽略NaN值）
        valid_values = result[~np.isnan(result)]
        assert (valid_values >= 0).all()
        assert (valid_values <= 100).all()

    def test_macd_function(self):
        """测试MACD模拟函数"""
        data = np.random.rand(50) * 100 + 50  # 生成50个随机价格

        macd, signal, hist = MockTalibFunctions.mock_macd(data)

        # 验证返回三个数组
        assert len(macd) == len(data)
        assert len(signal) == len(data)
        assert len(hist) == len(data)

        # 验证数组类型
        assert isinstance(macd, np.ndarray)
        assert isinstance(signal, np.ndarray)
        assert isinstance(hist, np.ndarray)

    def test_bbands_function(self):
        """测试布林带模拟函数"""
        data = np.random.rand(30) * 100 + 50

        upper, middle, lower = MockTalibFunctions.mock_bbands(data)

        # 验证返回三个数组
        assert len(upper) == len(data)
        assert len(middle) == len(data)
        assert len(lower) == len(data)

        # 验证布林带关系（忽略NaN值）
        valid_mask = ~(np.isnan(upper) | np.isnan(middle) | np.isnan(lower))
        if valid_mask.any():
            assert (upper[valid_mask] >= middle[valid_mask]).all()
            assert (middle[valid_mask] >= lower[valid_mask]).all()


class TestMockPatchManager:
    """MockPatchManager类的单元测试"""

    def test_patch_manager_context(self):
        """测试补丁管理器上下文管理"""
        mock_data = pd.DataFrame(
            {
                "open": [100, 101, 102],
                "high": [101, 102, 103],
                "low": [99, 100, 101],
                "close": [100.5, 101.5, 102.5],
                "volume": [1000, 1100, 1200],
            }
        )

        manager = MockPatchManager()
        manager.create_talib_patches()
        manager.create_data_loader_patch(mock_data)

        # 测试上下文管理器
        with manager as patches:
            assert isinstance(patches, dict)
            assert len(patches) > 0
            # 在这里，所有的补丁都应该是活跃的

        # 退出上下文后，补丁应该被清理
        # 这里我们无法直接验证，但至少确保没有异常

    def test_patch_manager_manual_setup_cleanup(self):
        """测试补丁管理器手动设置和清理"""
        mock_data = pd.DataFrame(
            {
                "open": [100, 101],
                "high": [101, 102],
                "low": [99, 100],
                "close": [100.5, 101.5],
                "volume": [1000, 1100],
            }
        )

        manager = MockPatchManager()

        # 手动设置补丁
        manager.create_talib_patches()
        manager.create_data_loader_patch(mock_data)
        patches = manager.start_all_patches()
        assert len(patches) > 0

        # 手动清理补丁
        manager.stop_all_patches()
        # 确保没有异常发生


class TestCreateStandardTestEnvironment:
    """测试标准测试环境创建函数"""

    def test_create_standard_environment_default(self):
        """测试默认参数创建标准测试环境"""
        with create_standard_test_environment() as mocks:
            # 验证返回的是字典
            assert isinstance(mocks, dict)

            # 验证包含模拟对象（使用数字键）
            assert len(mocks) > 0
            # 验证所有值都是MagicMock对象
            for _key, value in mocks.items():
                assert isinstance(value, MagicMock)

    def test_create_standard_environment_custom_data(self):
        """测试使用自定义数据创建标准测试环境"""
        custom_data = pd.DataFrame(
            {
                "open": [50, 51],
                "high": [51, 52],
                "low": [49, 50],
                "close": [50.5, 51.5],
                "volume": [2000, 2100],
            }
        )

        with create_standard_test_environment(mock_data=custom_data) as mocks:
            # 验证模拟环境设置成功
            assert isinstance(mocks, dict)
            assert len(mocks) > 0
            # 验证所有值都是MagicMock对象
            for _key, value in mocks.items():
                assert isinstance(value, MagicMock)

    def test_create_standard_environment_context_cleanup(self):
        """测试标准测试环境的上下文清理"""
        # 测试正常退出
        with create_standard_test_environment() as mocks:
            assert mocks is not None

        # 测试异常退出
        try:
            with create_standard_test_environment() as mocks:
                raise ValueError("测试异常")
        except ValueError:
            pass  # 预期的异常

        # 确保没有其他异常发生


class TestIntegration:
    """集成测试"""

    def test_full_workflow(self):
        """测试完整的模拟工作流程"""
        # 生成模拟数据
        stock_data = MockDataGenerator.generate_stock_data(
            start_date="2023-01-01", end_date="2023-01-31", seed=42
        )

        # 生成技术指标
        indicators_df = MockDataGenerator.generate_technical_indicators(stock_data)

        # 使用标准测试环境
        with create_standard_test_environment(mock_data=stock_data) as mocks:
            # 验证数据和指标的一致性
            assert len(stock_data) == len(indicators_df["ma_5"])
            assert len(stock_data) == len(indicators_df["rsi"])

            # 验证模拟环境设置成功
            assert isinstance(mocks, dict)
            assert len(mocks) > 0

    def test_talib_functions_consistency(self):
        """测试talib函数模拟的一致性"""
        data = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])

        # 多次调用应该返回相同结果（如果使用相同参数）
        sma1 = MockTalibFunctions.mock_sma(data, timeperiod=3)
        sma2 = MockTalibFunctions.mock_sma(data, timeperiod=3)

        np.testing.assert_array_equal(sma1, sma2)

        # 不同参数应该返回不同结果
        sma3 = MockTalibFunctions.mock_sma(data, timeperiod=5)
        assert not np.array_equal(sma1, sma3)

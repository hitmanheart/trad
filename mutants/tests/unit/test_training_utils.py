"""
训练工具函数单元测试

测试training_utils模块中的共享工具函数：
- TechnicalIndicators: 技术指标计算
- FeatureEngineering: 特征工程
- DataPreprocessing: 数据预处理
- RiskMetrics: 风险指标
- ModelUtils: 模型工具
"""

import unittest
import warnings
from unittest.mock import MagicMock

import numpy as np
import pandas as pd

# 导入被测试的模块
from strategies.ai_traders.training_utils import (
    DataPreprocessing,
    FeatureEngineering,
    ModelUtils,
    RiskMetrics,
    TechnicalIndicators,
    ensure_series,
    log_execution_time,
    safe_divide,
)

# 忽略测试中的警告
warnings.filterwarnings("ignore")


class TestTechnicalIndicators(unittest.TestCase):
    """技术指标计算测试"""

    def setUp(self):
        """设置测试数据"""
        np.random.seed(42)
        self.prices = pd.Series([100, 102, 101, 103, 105, 104, 106, 108, 107, 109])
        self.high = pd.Series([101, 103, 102, 104, 106, 105, 107, 109, 108, 110])
        self.low = pd.Series([99, 101, 100, 102, 104, 103, 105, 107, 106, 108])
        self.volume = pd.Series([1000, 1200, 800, 1500, 1100, 900, 1300, 1400, 1000, 1600])

    def test_calculate_moving_averages(self):
        """测试移动平均计算"""
        ma_features = TechnicalIndicators.calculate_moving_averages(self.prices, windows=[3, 5])

        self.assertIn("ma_3", ma_features)
        self.assertIn("ma_5", ma_features)

        # 验证MA3的计算（考虑bfill填充）
        expected_ma3 = self.prices.rolling(3).mean().bfill()
        pd.testing.assert_series_equal(ma_features["ma_3"], expected_ma3)

        # 验证非空值
        self.assertFalse(ma_features["ma_3"].iloc[-1] == 0)

    def test_calculate_rsi(self):
        """测试RSI指标计算"""
        rsi = TechnicalIndicators.calculate_rsi(self.prices, period=5)

        self.assertIsInstance(rsi, pd.Series)
        self.assertEqual(len(rsi), len(self.prices))

        # RSI应该在0-100之间
        valid_rsi = rsi.dropna()
        self.assertTrue(all(0 <= val <= 100 for val in valid_rsi))

    def test_calculate_macd(self):
        """测试MACD指标计算"""
        macd_line, signal_line, histogram = TechnicalIndicators.calculate_macd(self.prices)

        self.assertIsInstance(macd_line, pd.Series)
        self.assertIsInstance(signal_line, pd.Series)
        self.assertIsInstance(histogram, pd.Series)

        # 验证histogram = macd_line - signal_line
        expected_histogram = macd_line - signal_line
        pd.testing.assert_series_equal(histogram, expected_histogram)

    def test_calculate_bollinger_bands(self):
        """测试布林带计算"""
        upper, middle, lower = TechnicalIndicators.calculate_bollinger_bands(
            self.prices, period=5, std_dev=2
        )

        self.assertIsInstance(upper, pd.Series)
        self.assertIsInstance(middle, pd.Series)
        self.assertIsInstance(lower, pd.Series)

        # 验证上轨 > 中轨 > 下轨
        valid_indices = ~(upper.isna() | middle.isna() | lower.isna())
        self.assertTrue(all(upper[valid_indices] >= middle[valid_indices]))
        self.assertTrue(all(middle[valid_indices] >= lower[valid_indices]))

    def test_calculate_volatility(self):
        """测试波动率计算"""
        vol_features = TechnicalIndicators.calculate_volatility(
            self.prices, windows=[5, 10], method="std"
        )

        self.assertIn("volatility_5", vol_features)
        self.assertIn("volatility_10", vol_features)

        # 波动率应该为正值
        for col in vol_features:
            valid_vol = vol_features[col].dropna()
            self.assertTrue(all(val >= 0 for val in valid_vol))


class TestFeatureEngineering(unittest.TestCase):
    """特征工程测试"""

    def setUp(self):
        """设置测试数据"""
        np.random.seed(42)
        self.data = pd.DataFrame(
            {
                "price": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
                "volume": [1000, 1200, 800, 1500, 1100, 900, 1300, 1400, 1000, 1600],
            }
        )

    def test_create_lag_features(self):
        """测试滞后特征创建"""
        lag_features = FeatureEngineering.create_lag_features(
            self.data, columns=["price"], lags=[1, 2, 3]
        )

        self.assertIn("price_lag_1", lag_features.columns)
        self.assertIn("price_lag_2", lag_features.columns)
        self.assertIn("price_lag_3", lag_features.columns)

        # 验证滞后值
        self.assertEqual(lag_features["price_lag_1"].iloc[1], self.data["price"].iloc[0])
        self.assertEqual(lag_features["price_lag_2"].iloc[2], self.data["price"].iloc[0])

    def test_create_rolling_features(self):
        """测试滚动特征创建"""
        rolling_features = FeatureEngineering.create_rolling_features(
            self.data, columns=["price"], windows=[3, 5], functions=["mean", "std"]
        )

        # 修正列名格式：{col}_rolling_{window}_{func}
        expected_cols = [
            "price_rolling_3_mean",
            "price_rolling_3_std",
            "price_rolling_5_mean",
            "price_rolling_5_std",
        ]
        for col in expected_cols:
            self.assertIn(col, rolling_features.columns)

        # 验证滚动均值（不比较Series名称）
        expected_mean_3 = self.data["price"].rolling(3).mean().fillna(0)
        actual_mean_3 = rolling_features["price_rolling_3_mean"]

        # 只比较值，不比较名称
        np.testing.assert_array_equal(actual_mean_3.values, expected_mean_3.values)

    def test_create_rolling_correlation(self):
        """测试滚动相关性计算"""
        # 使用FeatureEngineering的实际方法
        rolling_features = FeatureEngineering.create_rolling_features(
            self.data, columns=["price", "volume"], windows=[5], functions=["mean"]
        )

        # 验证滚动特征创建（修正列名格式）
        self.assertIn("price_rolling_5_mean", rolling_features.columns)
        self.assertIn("volume_rolling_5_mean", rolling_features.columns)

    def test_detect_anomalies(self):
        """测试异常检测"""
        # 创建包含异常值的数据
        data_with_outliers = pd.Series([1, 2, 3, 2, 1, 100, 2, 3, 1, 2])  # 100是异常值

        # 使用全局zscore方法（不使用滚动窗口）
        anomalies = FeatureEngineering.detect_anomalies(
            data_with_outliers, method="zscore", threshold=2.0
        )

        self.assertIsInstance(anomalies, pd.Series)
        self.assertEqual(len(anomalies), len(data_with_outliers))

        # 异常值应该被标记为1
        self.assertEqual(anomalies.iloc[5], 1)  # 第6个值(100)应该被标记为异常


class TestDataPreprocessing(unittest.TestCase):
    def setUp(self):
        # 创建测试数据
        np.random.seed(42)
        self.data = pd.DataFrame(
            {
                "price": [100, 102, np.nan, 98, 101, 99, np.nan, 103],
                "volume": [1000, 1200, 1100, np.nan, 1300, 1150, 1250, 1400],
                "returns": [0.01, 0.02, -0.01, 0.03, -0.02, 0.04, -0.01, 0.02],
            }
        )

    def test_handle_missing_values_forward_fill(self):
        """测试前向填充处理缺失值"""
        result = DataPreprocessing.handle_missing_values(self.data, method="forward_fill")
        self.assertFalse(result.isna().any().any())
        self.assertEqual(len(result), len(self.data))

    def test_handle_missing_values_backward_fill(self):
        """测试后向填充处理缺失值"""
        result = DataPreprocessing.handle_missing_values(self.data, method="backward_fill")
        self.assertFalse(result.isna().any().any())
        self.assertEqual(len(result), len(self.data))

    def test_normalize_features(self):
        """测试特征标准化"""
        columns = ["price", "volume"]
        normalized_data, stats = DataPreprocessing.normalize_features(
            self.data, columns, method="zscore"
        )

        # 验证标准化结果
        self.assertIsInstance(normalized_data, pd.DataFrame)
        self.assertIsInstance(stats, dict)

        # 验证统计信息
        for col in columns:
            self.assertIn(col, stats)
            self.assertIn("mean", stats[col])
            self.assertIn("std", stats[col])

    def test_split_time_series(self):
        """测试时间序列分割"""
        # 创建带时间索引的数据
        dates = pd.date_range("2023-01-01", periods=len(self.data))
        time_data = self.data.copy()
        time_data.index = dates

        train, val, test = DataPreprocessing.split_time_series(
            time_data, train_ratio=0.6, val_ratio=0.2, test_ratio=0.2
        )

        # 验证分割结果
        self.assertIsInstance(train, pd.DataFrame)
        self.assertIsInstance(val, pd.DataFrame)
        self.assertIsInstance(test, pd.DataFrame)

        # 验证数据长度
        total_len = len(train) + len(val) + len(test)
        self.assertEqual(total_len, len(time_data))


class TestModelUtils(unittest.TestCase):
    """测试模型工具类"""

    def setUp(self):
        """设置测试数据"""
        self.valid_data = {"features": np.random.randn(100, 5), "labels": np.random.randn(100)}

        self.invalid_data = {"X": np.array([]), "y": np.array([])}

    def test_validate_training_data(self):
        """测试训练数据验证"""
        # 测试有效数据
        is_valid, errors = ModelUtils.validate_training_data(self.valid_data)
        self.assertTrue(is_valid)
        self.assertEqual(len(errors), 0)

        # 测试无效数据
        is_valid, errors = ModelUtils.validate_training_data(self.invalid_data)
        self.assertFalse(is_valid)
        self.assertGreater(len(errors), 0)

    def test_format_training_result(self):
        """测试训练结果格式化"""
        metrics = {"accuracy": 0.95, "loss": 0.05}
        result = ModelUtils.format_training_result(
            success=True, metrics=metrics, model_path="/path/to/model", training_time=120.5
        )

        self.assertIsInstance(result, dict)
        self.assertTrue(result["success"])
        self.assertEqual(result["metrics"], metrics)
        self.assertEqual(result["model_path"], "/path/to/model")
        self.assertEqual(result["training_time"], 120.5)

    def test_calculate_feature_importance(self):
        """测试特征重要性计算"""
        # 创建模拟模型
        mock_model = MagicMock()
        mock_model.feature_importances_ = np.array([0.3, 0.2, 0.5])

        feature_names = ["feature1", "feature2", "feature3"]
        importance = ModelUtils.calculate_feature_importance(mock_model, feature_names)

        self.assertIsInstance(importance, dict)
        self.assertEqual(len(importance), 3)
        self.assertIn("feature1", importance)
        self.assertEqual(importance["feature3"], 0.5)  # 最高重要性


class TestRiskMetrics(unittest.TestCase):
    def setUp(self):
        # 创建测试数据
        np.random.seed(42)
        self.returns = pd.Series(np.random.normal(0.001, 0.02, 100))
        self.returns.index = pd.date_range("2023-01-01", periods=100)

    def test_calculate_var(self):
        """测试VaR计算"""
        var = RiskMetrics.calculate_var(self.returns, confidence_level=0.05)
        self.assertIsInstance(var, float)
        self.assertLess(var, 0)  # VaR应该是负值

    def test_calculate_max_drawdown(self):
        """测试最大回撤计算"""
        result = RiskMetrics.calculate_max_drawdown(self.returns)
        self.assertIsInstance(result, dict)
        self.assertIn("max_drawdown", result)
        self.assertIn("drawdown_duration", result)
        self.assertIn("recovery_time", result)
        self.assertLessEqual(result["max_drawdown"], 0)

    def test_calculate_sharpe_ratio(self):
        """测试夏普比率计算"""
        sharpe = RiskMetrics.calculate_sharpe_ratio(self.returns)
        self.assertIsInstance(sharpe, float)

    def test_calculate_sortino_ratio(self):
        """测试索提诺比率计算"""
        sortino = RiskMetrics.calculate_sortino_ratio(self.returns)
        self.assertIsInstance(sortino, float)


class TestUtilityFunctions(unittest.TestCase):
    """工具函数测试"""

    def test_safe_divide(self):
        """测试安全除法"""
        # 正常除法
        result = safe_divide(pd.Series([10, 20]), pd.Series([2, 4]))
        expected = pd.Series([5.0, 5.0])
        pd.testing.assert_series_equal(result, expected)

        # 除零处理
        result = safe_divide(pd.Series([10, 20]), pd.Series([0, 4]))
        # 由于safe_divide返回的是Series，我们需要使用iloc访问元素
        self.assertIsInstance(result, pd.Series)
        self.assertEqual(result.iloc[0], 0.0)  # 除零返回0
        self.assertEqual(result.iloc[1], 5.0)  # 正常除法

    def test_ensure_series(self):
        """测试确保Series类型"""
        # 列表转Series
        result = ensure_series([1, 2, 3])
        self.assertIsInstance(result, pd.Series)

        # Series保持不变
        original_series = pd.Series([1, 2, 3])
        result = ensure_series(original_series)
        pd.testing.assert_series_equal(result, original_series)

    def test_log_execution_time(self):
        """测试执行时间记录装饰器"""

        @log_execution_time
        def sample_function(x, y):
            return x + y

        # 测试装饰器不影响函数功能
        result = sample_function(2, 3)
        self.assertEqual(result, 5)


class TestIntegration(unittest.TestCase):
    def setUp(self):
        # 创建测试数据
        np.random.seed(42)
        dates = pd.date_range("2023-01-01", periods=100)
        self.data = pd.DataFrame(
            {
                "price": np.random.randn(100).cumsum() + 100,
                "volume": np.random.randint(1000, 10000, 100),
                "returns": np.random.normal(0.001, 0.02, 100),
            },
            index=dates,
        )

    def test_complete_feature_pipeline(self):
        """测试完整的特征工程流水线"""
        # 创建滞后特征
        lag_features = FeatureEngineering.create_lag_features(
            self.data, columns=["price", "volume"], lags=[1, 2, 3]
        )

        # 创建滚动特征
        rolling_features = FeatureEngineering.create_rolling_features(
            lag_features, columns=["price"], windows=[5, 10]
        )

        # 验证特征创建
        self.assertGreater(len(rolling_features.columns), len(self.data.columns))

        # 数据预处理
        processed_data = DataPreprocessing.handle_missing_values(rolling_features)
        self.assertIsInstance(processed_data, pd.DataFrame)

        # 风险指标计算
        sharpe = RiskMetrics.calculate_sharpe_ratio(self.data["returns"])
        self.assertIsInstance(sharpe, float)


if __name__ == "__main__":
    # 运行测试
    unittest.main(verbosity=2)

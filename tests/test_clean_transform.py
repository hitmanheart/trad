import unittest

import numpy as np
import pandas as pd

from trad_data.clean_transform import DataCleaner


class TestDataCleaner(unittest.TestCase):
    def setUp(self):
        # 创建测试数据
        self.df = pd.DataFrame(
            {
                "open": [10.0, 11.0, 12.0, np.nan, 14.0],
                "close": [10.5, 11.5, 12.5, 13.5, 14.5],
                "high": [11.0, 12.0, 13.0, 14.0, 15.0],
                "low": [10.0, 11.0, 12.0, 13.0, 14.0],
                "volume": [1000, 2000, 3000, np.nan, 5000],
                "symbol": ["A", "A", np.nan, "A", "A"],
            }
        )
        self.cleaner = DataCleaner()

    def test_handle_missing_values_fill(self):
        # 测试填充缺失值
        df_clean = self.cleaner.handle_missing_values(
            self.df, config={"default_strategy": "mean", "per_field_strategy": {"symbol": "mode"}}
        )

        # 检查数值列缺失值是否被填充
        self.assertFalse(df_clean["open"].isna().any())
        self.assertFalse(df_clean["volume"].isna().any())

        # 检查非数值列缺失值是否被填充
        self.assertFalse(df_clean["symbol"].isna().any())

        # 检查填充值是否正确
        self.assertAlmostEqual(df_clean["open"].iloc[3], self.df["open"].mean(skipna=True))
        self.assertAlmostEqual(df_clean["volume"].iloc[3], self.df["volume"].mean(skipna=True))
        self.assertEqual(df_clean["symbol"].iloc[2], "A")  # 最频繁值

    def test_handle_missing_values_drop(self):
        # 测试删除缺失值
        df_clean = self.cleaner.handle_missing_values(self.df, config={"default_strategy": "drop"})

        # 检查是否还有缺失值
        self.assertFalse(df_clean.isna().any().any())

        # 检查行数是否正确减少
        self.assertEqual(len(df_clean), 3)  # 原始5行，删除2行有缺失值的

    def test_handle_outliers_clip(self):
        # 测试截断异常值
        # 添加明显的异常值
        df_with_outliers = self.df.copy()
        df_with_outliers.loc[0, "open"] = 100  # 异常大值
        df_with_outliers.loc[4, "close"] = 0.1  # 异常小值

        df_clean = self.cleaner.handle_outliers(df_with_outliers, method="clip", threshold=2.0)

        # 检查异常值是否被截断
        self.assertLess(df_clean["open"].iloc[0], 100)
        self.assertGreater(df_clean["close"].iloc[4], 0.1)

    def test_handle_outliers_remove(self):
        # 测试删除异常值
        # 添加明显的异常值
        df_with_outliers = self.df.copy()
        df_with_outliers.loc[0, "open"] = 100  # 异常大值
        df_with_outliers.loc[4, "close"] = 0.1  # 异常小值

        df_clean = self.cleaner.handle_outliers(df_with_outliers, method="remove", threshold=2.0)

        # 检查异常值是否被删除
        self.assertEqual(len(df_clean), 3)  # 删除了2个异常值

    def test_normalize_data_standard(self):
        # 测试标准化数据（标准差标准化）
        df_norm = self.cleaner.normalize_data(self.df, method="standard")

        # 检查标准化后的数据是否有零均值和单位方差
        for col in ["open", "close", "high", "low", "volume"]:
            if df_norm[col].notna().any():
                self.assertAlmostEqual(df_norm[col].mean(skipna=True), 0, places=10)
                self.assertAlmostEqual(df_norm[col].std(skipna=True), 1, places=10)

    def test_normalize_data_minmax(self):
        # 测试标准化数据（最小最大标准化）
        df_norm = self.cleaner.normalize_data(self.df, method="minmax")

        # 检查标准化后的数据是否在[0, 1]范围内
        for col in ["open", "close", "high", "low", "volume"]:
            if df_norm[col].notna().any():
                self.assertGreaterEqual(df_norm[col].min(skipna=True), 0)
                self.assertLessEqual(df_norm[col].max(skipna=True), 1)

    def test_create_technical_indicators(self):
        # 测试创建技术指标
        df_with_indicators = self.cleaner.create_technical_indicators(self.df)

        # 检查是否添加了新的指标列
        expected_indicators = [
            "sma_5",
            "sma_10",
            "sma_20",
            "bb_mid",
            "bb_upper",
            "bb_lower",
            "rsi",
            "ema_12",
            "ema_26",
            "macd",
            "macd_signal",
            "volume_ma_5",
            "volume_ma_10",
        ]
        for indicator in expected_indicators:
            self.assertIn(indicator, df_with_indicators.columns)

    def test_clean_and_transform(self):
        # 测试一站式清洗和转换
        config = {
            "missing_values": {"method": "fill", "fill_value": "mean"},
            "outliers": {"method": "clip", "threshold": 3.0},
            "create_indicators": True,
            "normalization": {"method": "standard"},
        }

        df_clean = self.cleaner.clean_and_transform(self.df, config)

        # 检查是否没有缺失值
        self.assertFalse(df_clean.isna().any().any())

        # 检查是否包含技术指标
        self.assertIn("sma_5", df_clean.columns)
        self.assertIn("rsi", df_clean.columns)
        self.assertIn("macd", df_clean.columns)


if __name__ == "__main__":
    unittest.main()

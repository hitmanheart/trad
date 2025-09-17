"""
FeatureBus类的单元测试
"""

import unittest
from datetime import date

import pandas as pd

from news.feature_bus import FeatureBus


class TestFeatureBus(unittest.TestCase):
    """FeatureBus类的单元测试"""

    def setUp(self):
        """测试前的准备工作"""
        self.feature_bus = FeatureBus()

    def test_align_features_to_dates(self):
        """测试特征对齐功能"""
        # 准备测试数据
        features = [
            {"date": date(2023, 1, 1), "value": 1.0},
            {"date": date(2023, 1, 3), "value": 3.0},
            {"date": date(2023, 1, 5), "value": 5.0},
        ]
        feature_df = pd.DataFrame(features).set_index("date")

        target_dates = pd.to_datetime(
            [
                date(2023, 1, 1),
                date(2023, 1, 2),
                date(2023, 1, 3),
                date(2023, 1, 4),
                date(2023, 1, 5),
            ]
        )

        # 执行对齐
        result = self.feature_bus.align_features_to_dates(feature_df, target_dates)

        # 验证结果
        self.assertEqual(len(result), len(target_dates))
        self.assertIn("value", result.columns)
        self.assertTrue(pd.isna(result.loc[pd.Timestamp("2023-01-02"), "value"]))  # 验证填充
        self.assertEqual(result.loc[pd.Timestamp("2023-01-01"), "value"], 1.0)  # 验证保留

    def test_aggregate_features_by_date(self):
        """测试按日期聚合特征功能"""
        # 准备测试数据
        features = [
            {"date": date(2023, 1, 1), "value1": 1.0, "value2": 2.0},
            {"date": date(2023, 1, 1), "value1": 3.0, "value2": 4.0},
            {"date": date(2023, 1, 2), "value1": 5.0, "value2": 6.0},
        ]
        feature_df = pd.DataFrame(features)

        # 执行聚合
        result = self.feature_bus.aggregate_features_by_date(feature_df)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertEqual(len(result), 2)  # 2个不同的日期
        self.assertIn("value1", result.columns)
        self.assertIn("value2", result.columns)
        # 验证聚合结果 (默认是mean)
        self.assertEqual(result.loc[result["date"] == date(2023, 1, 1), "value1"].iloc[0], 2.0)

    def test_normalize_features(self):
        """测试特征标准化功能"""
        # 准备测试数据
        data = {"feature1": [1, 2, 3, 4, 5], "feature2": [10, 20, 30, 40, 50]}
        df = pd.DataFrame(data)

        # 测试Z-Score标准化
        normalized_z = self.feature_bus.normalize_features(df, method="z-score")
        self.assertEqual(normalized_z.shape, df.shape)
        self.assertAlmostEqual(normalized_z["feature1"].mean(), 0)
        self.assertAlmostEqual(normalized_z["feature1"].std(), 1, places=5)

        # 测试Min-Max标准化
        normalized_mm = self.feature_bus.normalize_features(df, method="min-max")
        self.assertEqual(normalized_mm.shape, df.shape)
        self.assertAlmostEqual(normalized_mm["feature1"].min(), 0)
        self.assertAlmostEqual(normalized_mm["feature1"].max(), 1)

        # 测试Robust标准化
        normalized_rb = self.feature_bus.normalize_features(df, method="robust")
        self.assertIsInstance(normalized_rb, pd.DataFrame)
        self.assertEqual(normalized_rb.shape, df.shape)

    def test_get_feature_stats(self):
        """测试获取特征统计信息功能"""
        # 准备测试数据
        data = {"feature1": [1, 2, 3, 4, 5], "feature2": [10, 20, 30, 40, 50]}
        df = pd.DataFrame(data)

        # 获取统计信息
        stats = self.feature_bus.get_feature_stats(df)

        # 验证结果
        self.assertIn("feature1", stats)
        self.assertIn("feature2", stats)
        self.assertIn("mean", stats["feature1"])
        self.assertIn("std", stats["feature1"])
        self.assertEqual(stats["feature1"]["mean"], 3.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

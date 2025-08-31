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
        target_dates = [date(2023, 1, 1), date(2023, 1, 2), date(2023, 1, 3), date(2023, 1, 4), date(2023, 1, 5)]

        # 执行对齐
        result = self.feature_bus.align_features_to_dates(features, target_dates)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertEqual(len(result), len(target_dates))
        self.assertIn("value", result.columns)

    def test_aggregate_features_by_date(self):
        """测试按日期聚合特征功能"""
        # 准备测试数据
        features = pd.DataFrame(
            [
                {"date": date(2023, 1, 1), "news_signal": 1.0, "policy_signal": 2.0, "composite_signal": 1.5},
                {"date": date(2023, 1, 1), "news_signal": 3.0, "policy_signal": 4.0, "composite_signal": 3.5},
                {"date": date(2023, 1, 2), "news_signal": 5.0, "policy_signal": 6.0, "composite_signal": 5.5},
            ]
        )

        # 执行聚合
        result = self.feature_bus.aggregate_features_by_date(features)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertEqual(len(result), 2)  # 2个不同的日期
        self.assertIn("news_signal", result.columns)
        self.assertIn("policy_signal", result.columns)
        self.assertIn("composite_signal", result.columns)

    def test_normalize_features(self):
        """测试特征标准化功能"""
        # 准备测试数据
        df = pd.DataFrame({"feature1": [1, 2, 3, 4, 5], "feature2": [10, 20, 30, 40, 50]})

        # 测试Z-score标准化
        normalized = self.feature_bus.normalize_features(df, method="zscore")
        self.assertIsInstance(normalized, pd.DataFrame)
        self.assertEqual(normalized.shape, df.shape)

        # 测试Min-Max标准化
        normalized = self.feature_bus.normalize_features(df, method="minmax")
        self.assertIsInstance(normalized, pd.DataFrame)
        self.assertEqual(normalized.shape, df.shape)

        # 测试Robust标准化
        normalized = self.feature_bus.normalize_features(df, method="robust")
        self.assertIsInstance(normalized, pd.DataFrame)
        self.assertEqual(normalized.shape, df.shape)

    def test_get_feature_stats(self):
        """测试获取特征统计信息功能"""
        # 准备测试数据
        df = pd.DataFrame({"feature1": [1, 2, 3, 4, 5], "feature2": [10, 20, 30, 40, 50]})

        # 获取统计信息
        stats = self.feature_bus.get_feature_stats(df)

        # 验证结果
        self.assertIsInstance(stats, dict)
        self.assertIn("feature1", stats)
        self.assertIn("feature2", stats)
        self.assertIn("mean", stats["feature1"])
        self.assertIn("std", stats["feature1"])


if __name__ == "__main__":
    unittest.main()

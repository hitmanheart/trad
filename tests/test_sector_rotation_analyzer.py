import unittest

import numpy as np
import pandas as pd

from strategies.sector_rotation_analyzer import SectorRotationAnalyzer


class TestSectorRotationAnalyzer(unittest.TestCase):
    def setUp(self):
        """设置测试环境"""
        self.config = {"top_sectors_to_recommend": 3, "lookback_period": 20}
        self.analyzer = SectorRotationAnalyzer(self.config)

        # 创建模拟的板块数据
        dates = pd.date_range("2024-01-01", periods=30, freq="D")
        sectors = ["科技", "金融", "医药", "消费", "能源"]

        data = []
        for date in dates:
            for sector in sectors:
                # 生成模拟价格数据，科技板块表现较好
                base_price = 100
                if sector == "科技":
                    price = base_price * (1 + np.random.normal(0.001, 0.02))
                elif sector == "金融":
                    price = base_price * (1 + np.random.normal(0.0005, 0.015))
                else:
                    price = base_price * (1 + np.random.normal(0, 0.01))

                data.append({"date": date, "sector": sector, "close": price})

        self.sample_data = pd.DataFrame(data)

    def test_load_sector_data(self):
        """测试加载板块数据"""
        self.analyzer.load_sector_data(self.sample_data)
        self.assertIsNotNone(self.analyzer.sector_data)
        self.assertEqual(len(self.analyzer.sector_data), len(self.sample_data))

    def test_calculate_sector_returns(self):
        """测试计算板块收益率"""
        self.analyzer.load_sector_data(self.sample_data)
        returns = self.analyzer._calculate_sector_returns()

        self.assertIsInstance(returns, pd.DataFrame)
        self.assertEqual(len(returns.columns), 5)  # 5个板块
        self.assertIn("科技", returns.columns)
        self.assertIn("金融", returns.columns)

    def test_calculate_sector_volatility(self):
        """测试计算板块波动率"""
        self.analyzer.load_sector_data(self.sample_data)
        returns = self.analyzer._calculate_sector_returns()
        volatility = self.analyzer._calculate_sector_volatility(returns)

        self.assertIsInstance(volatility, pd.Series)
        self.assertEqual(len(volatility), 5)  # 5个板块
        self.assertTrue(all(volatility >= 0))  # 波动率应该非负

    def test_calculate_relative_strength(self):
        """测试计算相对强度"""
        self.analyzer.load_sector_data(self.sample_data)
        returns = self.analyzer._calculate_sector_returns()
        relative_strength = self.analyzer._calculate_relative_strength(returns)

        self.assertIsInstance(relative_strength, pd.Series)
        self.assertEqual(len(relative_strength), 5)  # 5个板块

    def test_calculate_sector_heat(self):
        """测试计算板块热度"""
        self.analyzer.load_sector_data(self.sample_data)
        returns = self.analyzer._calculate_sector_returns()
        sector_heat = self.analyzer._calculate_sector_heat(returns)

        self.assertIsInstance(sector_heat, pd.Series)
        self.assertEqual(len(sector_heat), 5)  # 5个板块
        # 热度应该在0-1之间
        self.assertTrue(all(sector_heat >= 0))
        self.assertTrue(all(sector_heat <= 1))

    def test_calculate_momentum_score(self):
        """测试计算动量评分"""
        self.analyzer.load_sector_data(self.sample_data)
        returns = self.analyzer._calculate_sector_returns()
        momentum_score = self.analyzer._calculate_momentum_score(returns)

        self.assertIsInstance(momentum_score, pd.Series)
        self.assertEqual(len(momentum_score), 5)  # 5个板块
        # 动量评分应该在-1到1之间
        self.assertTrue(all(momentum_score >= -1))
        self.assertTrue(all(momentum_score <= 1))

    def test_generate_recommendations(self):
        """测试生成投资建议"""
        self.analyzer.load_sector_data(self.sample_data)
        returns = self.analyzer._calculate_sector_returns()
        volatility = self.analyzer._calculate_sector_volatility(returns)
        relative_strength = self.analyzer._calculate_relative_strength(returns)
        sector_heat = self.analyzer._calculate_sector_heat(returns)

        recommendations = self.analyzer._generate_recommendations(
            returns, volatility, relative_strength, sector_heat
        )

        self.assertIsInstance(recommendations, dict)
        self.assertEqual(len(recommendations), 5)  # 5个板块

        # 检查建议类型
        valid_recommendations = {"强烈买入", "买入", "持有", "卖出", "强烈卖出"}
        for recommendation in recommendations.values():
            self.assertIn(recommendation, valid_recommendations)

    def test_analyze_complete_workflow(self):
        """测试完整的分析流程"""
        self.analyzer.load_sector_data(self.sample_data)
        results = self.analyzer.analyze()

        # 检查返回结果的结构
        expected_keys = {
            "sector_returns",
            "sector_volatility",
            "relative_strength",
            "sector_heat",
            "momentum_score",
            "recommendations",
        }
        self.assertEqual(set(results.keys()), expected_keys)

        # 检查每个结果的类型
        self.assertIsInstance(results["recommendations"], dict)
        self.assertEqual(len(results["recommendations"]), 5)

    def test_analyze_without_data(self):
        """测试没有数据时的分析"""
        results = self.analyzer.analyze()
        self.assertEqual(results, {})

    def test_empty_dataframe_handling(self):
        """测试空DataFrame的处理"""
        empty_df = pd.DataFrame()

        # 测试各个计算方法对空数据的处理
        volatility = self.analyzer._calculate_sector_volatility(empty_df)
        self.assertTrue(volatility.empty)

        relative_strength = self.analyzer._calculate_relative_strength(empty_df)
        self.assertTrue(relative_strength.empty)

        sector_heat = self.analyzer._calculate_sector_heat(empty_df)
        self.assertTrue(sector_heat.empty)

        momentum_score = self.analyzer._calculate_momentum_score(empty_df)
        self.assertTrue(momentum_score.empty)

    def test_single_sector_handling(self):
        """测试单个板块数据的处理"""
        # 创建只有一个板块的数据
        dates = pd.date_range("2024-01-01", periods=10, freq="D")
        single_sector_data = []

        for date in dates:
            single_sector_data.append(
                {"date": date, "sector": "科技", "close": 100 * (1 + np.random.normal(0, 0.01))}
            )

        single_df = pd.DataFrame(single_sector_data)
        self.analyzer.load_sector_data(single_df)

        results = self.analyzer.analyze()
        self.assertIsInstance(results, dict)
        self.assertIn("recommendations", results)
        self.assertEqual(len(results["recommendations"]), 1)


if __name__ == "__main__":
    unittest.main()

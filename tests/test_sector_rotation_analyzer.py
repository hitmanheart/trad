import unittest

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from core.logging.log_config import get_logger
from strategies.sector_rotation_analyzer import SectorRotationAnalyzer


class TestSectorRotationAnalyzer(unittest.TestCase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.logger = get_logger("TestSectorRotationAnalyzer")

    def setUp(self):
        # 创建测试数据
        self.sector_data = self._create_test_sector_data()
        self.config = {"lookback_period": 30, "top_n_sectors": 3}
        self.analyzer = SectorRotationAnalyzer(self.config)
        self.analyzer.load_sector_data(self.sector_data)

    def _create_test_sector_data(self) -> pd.DataFrame:
        # 创建测试板块数据
        dates = [datetime.now() - timedelta(days=i) for i in range(60)][::-1]
        sectors = ["科技", "金融", "消费", "医药", "工业", "能源"]

        # 重塑数据为宽格式，每个板块一列
        data = {"trade_date": dates}
        for sector in sectors:
            # 为不同板块生成不同的价格趋势
            base_price = 100 if sector == "科技" else 90 if sector == "金融" else 80
            trend = 0.02 if sector == "科技" else 0.01 if sector == "金融" else 0.005
            prices = []
            for i, _ in enumerate(dates):
                noise = np.random.normal(0, 0.01)
                price = base_price * (1 + trend) ** i * (1 + noise)
                prices.append(price)
            data[sector] = prices

        return pd.DataFrame(data).set_index("trade_date")

    def test_analyze(self):
        # 测试板块轮动分析
        result = self.analyzer.analyze()
        self.assertIsInstance(result, dict)
        self.assertIn("sector_returns", result)
        self.assertIn("sector_volatility", result)
        self.assertIn("relative_strength", result)
        self.assertIn("recommendations", result)

        # 检查返回值类型
        self.assertIsInstance(result["sector_returns"], pd.DataFrame)
        self.assertIsInstance(result["sector_volatility"], pd.Series)
        self.assertIsInstance(result["relative_strength"], pd.Series)
        self.assertIsInstance(result["recommendations"], list)

        # 检查推荐板块数量
        self.assertEqual(len(result["recommendations"]), self.config["top_n_sectors"])

    def test_calculate_sector_returns(self):
        # 测试板块收益率计算
        returns = self.analyzer._calculate_sector_returns()
        self.assertIsInstance(returns, pd.DataFrame)
        self.assertEqual(len(returns), len(self.sector_data) - 1)  # 因为pct_change会丢失第一行

    def test_calculate_sector_volatility(self):
        # 测试板块波动率计算
        returns = self.analyzer._calculate_sector_returns()
        volatility = self.analyzer._calculate_sector_volatility(returns)
        self.assertIsInstance(volatility, pd.Series)
        self.assertEqual(len(volatility), len(self.sector_data.columns))

    def test_calculate_relative_strength(self):
        # 测试板块相对强度计算
        returns = self.analyzer._calculate_sector_returns()
        relative_strength = self.analyzer._calculate_relative_strength(returns)
        self.assertIsInstance(relative_strength, pd.Series)
        self.assertEqual(len(relative_strength), len(self.sector_data.columns))
        # 科技板块应该有最高的相对强度
        top_sector = relative_strength.idxmax()
        self.assertEqual(top_sector, "科技")

    def test_generate_recommendations(self):
        # 测试生成板块轮动建议
        returns = self.analyzer._calculate_sector_returns()
        volatility = self.analyzer._calculate_sector_volatility(returns)
        relative_strength = self.analyzer._calculate_relative_strength(returns)
        recommendations = self.analyzer._generate_recommendations(returns, volatility, relative_strength)
        self.assertIsInstance(recommendations, list)
        self.assertEqual(len(recommendations), self.config["top_n_sectors"])
        # 检查推荐格式
        for rec in recommendations:
            self.assertTrue(rec.startswith("超配 "))


if __name__ == "__main__":
    unittest.main()

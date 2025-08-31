import os
import sys
import unittest

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from news.loaders.eastmoney_news_loader import EastMoneyNewsLoader


class TestEastMoneyNewsLoader(unittest.TestCase):
    """测试东方财富新闻加载器"""

    def setUp(self):
        """测试初始化"""
        self.loader = EastMoneyNewsLoader()

    def test_initialization(self):
        """测试初始化"""
        self.assertEqual(self.loader.source_name, "东方财富网")
        self.assertEqual(self.loader.source_weight, 0.85)

    def test_fetch_market_news(self):
        """测试获取市场新闻"""
        news_list = self.loader.fetch_market_news(limit=5)
        self.assertIsInstance(news_list, list)

        if news_list:  # 如果有数据返回
            news = news_list[0]
            self.assertIn("id", news)
            self.assertIn("title", news)
            self.assertIn("content", news)
            self.assertIn("date", news)
            self.assertIn("source", news)
            self.assertIn("symbol", news)
            self.assertEqual(news["symbol"], "all")
            self.assertEqual(news["source"], "东方财富网")

    def test_fetch_stock_news(self):
        """测试获取个股新闻"""
        news_list = self.loader.fetch_stock_news(symbol="000001", limit=3)
        self.assertIsInstance(news_list, list)

        if news_list:  # 如果有数据返回
            news = news_list[0]
            self.assertEqual(news["symbol"], "000001")
            self.assertEqual(news["category"], "个股新闻")
            self.assertGreaterEqual(news["importance"], 4)

    def test_fetch_news_data_with_date_range(self):
        """测试带日期范围的新闻获取"""
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")

        news_list = self.loader.fetch_news_data(symbol="all", start_date=start_date, end_date=end_date, limit=5)

        self.assertIsInstance(news_list, list)

    def test_empty_response_handling(self):
        """测试空响应处理"""
        # 测试不存在的股票代码
        news_list = self.loader.fetch_stock_news(symbol="999999", limit=1)
        self.assertIsInstance(news_list, list)


if __name__ == "__main__":
    unittest.main()

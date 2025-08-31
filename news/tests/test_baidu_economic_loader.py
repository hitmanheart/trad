import os
import sys
import unittest

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from news.loaders.baidu_economic_loader import BaiduEconomicLoader


class TestBaiduEconomicLoader(unittest.TestCase):
    """测试百度经济热点加载器"""

    def setUp(self):
        """测试初始化"""
        self.loader = BaiduEconomicLoader()

    def test_initialization(self):
        """测试初始化"""
        self.assertEqual(self.loader.source_name, "百度经济热点")
        self.assertEqual(self.loader.source_weight, 0.9)

    def test_fetch_policy_news(self):
        """测试获取政策新闻"""
        news_list = self.loader.fetch_policy_news(limit=5)
        self.assertIsInstance(news_list, list)

        if news_list:  # 如果有数据返回
            news = news_list[0]
            self.assertIn("id", news)
            self.assertIn("title", news)
            self.assertIn("content", news)
            self.assertIn("date", news)
            self.assertIn("source", news)
            self.assertIn("symbol", news)
            self.assertIn("category", news)
            self.assertEqual(news["symbol"], "all")
            self.assertEqual(news["source"], "百度经济热点")
            self.assertEqual(news["category"], "宏观经济")

    def test_fetch_news_data_with_date_range(self):
        """测试带日期范围的新闻获取"""
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")

        news_list = self.loader.fetch_news_data(start_date=start_date, end_date=end_date, limit=5)

        self.assertIsInstance(news_list, list)

    def test_backup_data_generation(self):
        """测试备选数据生成"""
        backup_data = self.loader._fetch_backup_economic_data(limit=3)
        self.assertIsInstance(backup_data, list)
        self.assertLessEqual(len(backup_data), 3)

        if backup_data:
            news = backup_data[0]
            self.assertEqual(news["category"], "宏观经济")
            self.assertEqual(news["source"], "百度经济热点")


if __name__ == "__main__":
    unittest.main()

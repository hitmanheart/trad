import os
import sys
import unittest

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))



class TestBaiduEconomicLoader(unittest.TestCase):
"""测试百度经济热点加载器"""
    pass

    def setUp(self):
"""测试初始化"""
        self.loader = BaiduEconomicLoader()

        def test_initialization(self):
"""测试初始化"""
self.assertEqual(self.loader.source_name, "百度经济热点")
self.assertEqual(self.loader.source_weight, 0.9)

            def test_fetch_policy_news(self):
"""测试获取政策新闻"""

                if news_list:  # 如果有数据返回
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


self.assertIsInstance(news_list, list)

                    def test_backup_data_generation(self):
"""测试备选数据生成"""
self.assertLessEqual(len(backup_data), 3)

                        if backup_data:
self.assertEqual(news["category"], "宏观经济")
self.assertEqual(news["source"], "百度经济热点")


                            if __name__ == "__main__":
unittest.main()

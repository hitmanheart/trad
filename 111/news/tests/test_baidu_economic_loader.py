"""
BaiduEconomicLoader类的单元测试
"""

import os
import sys
import unittest

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from news.loaders.baidu_economic_loader import BaiduEconomicLoader


class TestBaiduEconomicLoader(unittest.TestCase):
    """测试百度经济热点加载器"""

    def setUp(self):
        """测试初始化"""
        self.loader = BaiduEconomicLoader()

    def test_initialization(self):
        """测试初始化属性"""
        self.assertEqual(self.loader.source_name, "百度经济热点")
        self.assertEqual(self.loader.source_weight, 0.9)

    @patch("requests.get")
    def test_fetch_policy_news(self, mock_get):
        """测试获取政策新闻"""
        # 模拟一个成功的API响应
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "data": {
                "cards": [
                    {
                        "content": [
                            {
                                "title": "测试新闻标题",
                                "url": "http://example.com",
                                "update_time": int(datetime.now().timestamp()),
                            }
                        ]
                    }
                ]
            }
        }
        mock_get.return_value = mock_response

        news_list = self.loader.fetch_policy_news()

        self.assertIsInstance(news_list, list)
        self.assertGreater(len(news_list), 0)
        news = news_list[0]
        self.assertIn("title", news)
        self.assertIn("content", news)
        self.assertIn("date", news)
        self.assertIn("source", news)
        self.assertIn("symbol", news)
        self.assertIn("category", news)
        self.assertEqual(news["symbol"], "all")
        self.assertEqual(news["source"], "百度经济热点")
        self.assertEqual(news["category"], "宏观经济")

    @patch("requests.get")
    def test_fetch_news_data_with_date_range(self, mock_get):
        """测试带日期范围的新闻获取"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": {"cards": []}}  # 返回空数据以简化测试
        mock_get.return_value = mock_response

        start_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")

        news_list = self.loader.fetch_news_data(start_date=start_date, end_date=end_date)
        self.assertIsInstance(news_list, list)

    def test_backup_data_generation(self):
        """测试备选数据生成"""
        # 这个方法似乎是内部实现细节，并且依赖于一个固定的URL列表
        # 我们可以简单地调用它并检查返回类型和基本约束
        backup_data = self.loader._get_backup_data()
        self.assertIsInstance(backup_data, list)
        if backup_data:
            news = backup_data[0]
            self.assertIn("title", news)
            self.assertIn("content", news)
            self.assertEqual(news["category"], "宏观经济")
            self.assertEqual(news["source"], "百度经济热点")


if __name__ == "__main__":
    unittest.main(verbosity=2)

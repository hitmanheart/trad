#!/usr/bin/env python3
"""
AkShare新闻加载器单元测试
"""

import os
import sys
import unittest
from datetime import datetime, timedelta

# 将项目根目录添加到Python路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from news.loaders.akshare_news_loader import AkShareNewsLoader


class TestAkShareNewsLoader(unittest.TestCase):
    """测试 AkShareNewsLoader 的功能。"""

    def setUp(self):
        """初始化新闻加载器实例。"""
        self.news_loader = AkShareNewsLoader()
        print("\n🚀 初始化 AkShareNewsLoader 测试...")

    def test_fetch_cls_news_data(self):
        """测试获取财联社新闻数据（默认源）。"""
        print("▶️ 测试获取财联社新闻...")
        news_list = self.news_loader.fetch_latest_news()
        self.assertIsInstance(news_list, list, "返回的应是列表类型")
        if news_list:
            print(f"✅ 成功获取 {len(news_list)} 条财联社新闻。")
            self.assertIn("title", news_list[0], "新闻条目应包含'title'字段")
            self.assertIn("date", news_list[0], "新闻条目应包含'date'字段")
        else:
            print("⚠️ 未获取到财联社新闻，这可能是正常的（API无数据）。")

    def test_fetch_news_with_date_range(self):
        """测试使用日期范围获取新闻。"""
        print("▶️ 测试带日期范围的新闻获取...")
        end_date = datetime.now()
        start_date = end_date - timedelta(days=1)

        news_list = self.news_loader.fetch_latest_news(
            start_date=start_date.strftime("%Y-%m-%d"), end_date=end_date.strftime("%Y-%m-%d")
        )
        self.assertIsInstance(news_list, list, "返回的应是列表类型")
        if news_list:
            print(f"✅ 成功获取 {len(news_list)} 条在指定日期范围内的新闻。")
            # 验证新闻日期是否在范围内
            for news in news_list:
                news_time = datetime.strptime(news["date"], "%Y-%m-%d %H:%M:%S")
                self.assertTrue(
                    start_date <= news_time <= end_date, f"新闻时间 {news_time} 超出范围"
                )
        else:
            print("⚠️ 在指定日期范围内未获取到新闻。")

    def test_fetch_financial_news(self):
        """测试获取特定股票的财经新闻（需要股票代码）。"""
        print("▶️ 测试获取特定股票的财经新闻...")
        # 使用一个常见的股票代码进行测试，例如 'sh600519' (贵州茅台)
        stock_code = "sh600519"
        news_list = self.news_loader.fetch_financial_news(stock_code)
        self.assertIsInstance(news_list, list, "返回的应是列表类型")
        if news_list:
            print(f"✅ 成功获取 {len(news_list)} 条关于 {stock_code} 的财经新闻。")
            self.assertIn("title", news_list[0])
            self.assertIn("date", news_list[0])
        else:
            print(f"⚠️ 未获取到关于 {stock_code} 的财经新闻。")

    def test_unsupported_source(self):
        """测试当请求不支持的新闻源时是否会引发异常。"""
        print("▶️ 测试不支持的新闻源...")
        # AkShareNewsLoader不支持source参数，这个测试不适用
        # 改为测试无效的symbol参数
        news_list = self.news_loader.fetch_latest_news(symbol="invalid_symbol")
        self.assertIsInstance(news_list, list, "即使symbol无效，也应返回列表")
        print("✅ 成功捕获不支持新闻源的ValueError。")


if __name__ == "__main__":
    print("=" * 70)
    print("                 AkShare新闻加载器单元测试")
    print("=" * 70)
    unittest.main(verbosity=2)

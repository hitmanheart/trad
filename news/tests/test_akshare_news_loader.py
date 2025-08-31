import unittest

from news.loaders.akshare_news_loader import AkShareNewsLoader


class TestAkShareNewsLoader(unittest.TestCase):
    """AkShareNewsLoader类的单元测试"""

    def setUp(self):
        """测试前的准备工作"""
        self.news_loader = AkShareNewsLoader()

    def test_init(self):
        """测试初始化功能"""
        self.assertIsInstance(self.news_loader, AkShareNewsLoader)

    def test_fetch_news_data(self):
        """测试获取新闻数据功能"""
        # 测试获取新闻数据
        news_list = self.news_loader.fetch_news_data(limit=5)

        # 验证返回结果
        self.assertIsInstance(news_list, list)
        # 注意：由于依赖外部API，可能返回空列表，这是正常的

    def test_fetch_news_data_with_date_range(self):
        """测试带日期范围的新闻数据获取功能"""
        # 测试带日期范围的新闻数据获取
        news_list = self.news_loader.fetch_news_data(start_date="2023-01-01", end_date="2023-01-31", limit=5)

        # 验证返回结果
        self.assertIsInstance(news_list, list)

    def test_fetch_financial_news(self):
        """测试获取财经新闻功能"""
        # 测试获取特定股票的财经新闻
        # 使用一个常见的股票代码进行测试
        news_list = self.news_loader.fetch_financial_news("000001")

        # 验证返回结果
        self.assertIsInstance(news_list, list)
        # 注意：由于依赖外部API，可能返回空列表，这是正常的

    def test_fetch_financial_news_with_date_range(self):
        """测试带日期范围的财经新闻获取功能"""
        # 测试带日期范围的财经新闻获取
        news_list = self.news_loader.fetch_financial_news("000001", start_date="2023-01-01", end_date="2023-01-31")

        # 验证返回结果
        self.assertIsInstance(news_list, list)


if __name__ == "__main__":
    unittest.main()

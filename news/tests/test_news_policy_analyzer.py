import unittest

from datetime import date

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer


class TestNewsPolicyAnalyzer(unittest.TestCase):
    """NewsPolicyAnalyzer类的单元测试"""

    def setUp(self):
        """测试前的准备工作"""

        # 创建一个简单的mock data_cache
        class MockDataCache:
            def __init__(self):
                self.cache = {}

            def get_cached_data(self, *args, **kwargs):
                return None

            def save_data_to_cache(self, *args, **kwargs):
                pass

        # 创建NewsPolicyAnalyzer实例
        self.analyzer = NewsPolicyAnalyzer(data_cache=MockDataCache())

    def test_analyze_news_sentiment(self):
        """测试新闻情感分析功能"""
        # 测试正面情感
        positive_text = "股市大涨，投资者信心增强"
        sentiment = self.analyzer.analyze_news_sentiment(positive_text)
        self.assertIsInstance(sentiment, float)

        # 测试负面情感
        negative_text = "股市暴跌，投资者信心受挫"
        sentiment = self.analyzer.analyze_news_sentiment(negative_text)
        self.assertIsInstance(sentiment, float)

    def test_calculate_keyword_strength(self):
        """测试关键词强度计算功能"""
        # 测试空文本
        empty_text = ""
        strengths = self.analyzer._calculate_keyword_strength(empty_text)
        self.assertIsInstance(strengths, dict)

        # 测试包含关键词的文本
        test_text = "白酒行业迎来发展机遇，茅台股价上涨"
        strengths = self.analyzer._calculate_keyword_strength(test_text)
        self.assertIsInstance(strengths, dict)

    def test_get_source_weight(self):
        """测试来源权重获取功能"""
        # 测试已知来源
        weight = self.analyzer._get_source_weight("央视")
        self.assertEqual(weight, 1.0)

        # 测试未知来源（应返回默认权重）
        weight = self.analyzer._get_source_weight("未知来源")
        self.assertEqual(weight, 0.5)

    def test_calculate_decay_factor(self):
        """测试时效衰减因子计算功能"""
        # 测试正常情况
        decay = self.analyzer._calculate_decay_factor(1, 5)
        self.assertIsInstance(decay, float)
        self.assertGreaterEqual(decay, 0.0)
        self.assertLessEqual(decay, 1.0)

        # 测试超出持续时间的情况
        decay = self.analyzer._calculate_decay_factor(6, 5)
        self.assertEqual(decay, 0.0)

    def test_normalize_features(self):
        """测试特征归一化功能"""
        # 测试正常情况
        features = [1.0, 2.0, 3.0, 4.0, 5.0]
        normalized = self.analyzer._normalize_features(features)
        self.assertIsInstance(normalized, list)
        self.assertEqual(len(normalized), len(features))

        # 测试空列表
        normalized = self.analyzer._normalize_features([])
        self.assertEqual(normalized, [])

    def test_evaluate_news_impact(self):
        """测试新闻影响评估功能"""
        news_date = date.today()
        title = "测试新闻标题"
        content = "测试新闻内容，包含一些关键词如白酒、茅台等"
        source = "央视"

        result = self.analyzer.evaluate_news_impact(news_date, title, content, source)

        self.assertIsInstance(result, dict)
        self.assertIn("date", result)
        self.assertIn("title", result)
        self.assertIn("sentiment_score", result)
        self.assertIn("impact_score", result)
        self.assertIn("impact_direction", result)
        self.assertIn("source", result)
        self.assertIn("source_weight", result)

    def test_get_news_features_on_date(self):
        """测试获取指定日期新闻特征功能"""
        target_date = date.today()
        features = self.analyzer.get_news_features_on_date(target_date)
        self.assertIsInstance(features, list)

    def test_calculate_composite_news_signal(self):
        """测试复合新闻信号计算功能"""
        target_date = date.today()
        signal = self.analyzer.calculate_composite_news_signal(target_date)
        self.assertIsInstance(signal, float)
        self.assertGreaterEqual(signal, -1.0)
        self.assertLessEqual(signal, 1.0)


if __name__ == "__main__":
    unittest.main()

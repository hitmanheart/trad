import unittest

from datetime import date

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.loaders.nbs_news_loader import NBSNewsLoader
from news.loaders.nda_policy_loader import NDAPolicyLoader
from news.signal_fuser import SignalFuser


class TestV2Features(unittest.TestCase):
    """V2版本功能测试"""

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
        self.nda_loader = NDAPolicyLoader()
        self.nbs_loader = NBSNewsLoader()
        self.signal_fuser = SignalFuser()

    def test_policy_keyword_strength_calculation(self):
        """测试政策类关键词强度计算功能"""
        # 测试空文本
        empty_text = ""
        strengths = self.analyzer._calculate_policy_keyword_strength(empty_text)
        self.assertIsInstance(strengths, dict)

        # 测试包含政策关键词的文本
        test_text = "国家统计局发布了最新的经济数据，包括GDP和CPI等宏观指标"
        strengths = self.analyzer._calculate_policy_keyword_strength(test_text)
        self.assertIsInstance(strengths, dict)

    def test_policy_decay_factor(self):
        """测试政策类文本时效衰减因子计算功能"""
        # 测试正常情况
        decay = self.analyzer._get_policy_decay_factor(1)
        self.assertIsInstance(decay, float)
        self.assertGreaterEqual(decay, 0.0)
        self.assertLessEqual(decay, 1.0)

        # 测试超出持续时间的情况
        decay = self.analyzer._get_policy_decay_factor(8)
        self.assertEqual(decay, 0.0)

    def test_policy_sentiment_analysis(self):
        """测试政策类文本情感分析功能"""
        # 测试正面情感
        positive_text = "国家统计局发布数据显示经济持续向好"
        sentiment = self.analyzer.analyze_policy_sentiment(positive_text)
        self.assertIsInstance(sentiment, float)

        # 测试负面情感
        negative_text = "经济数据不及预期，市场担忧加剧"
        sentiment = self.analyzer.analyze_policy_sentiment(negative_text)
        self.assertIsInstance(sentiment, float)

    def test_policy_impact_evaluation(self):
        """测试政策影响评估功能"""
        policy_date = date.today()
        title = "国家统计局发布最新经济数据"
        content = "GDP增长超出预期，CPI保持稳定"
        source = "国家统计局"

        result = self.analyzer.evaluate_policy_impact(policy_date, title, content, source)

        self.assertIsInstance(result, dict)
        self.assertIn("date", result)
        self.assertIn("title", result)
        self.assertIn("sentiment_score", result)
        self.assertIn("impact_score", result)
        self.assertIn("impact_direction", result)
        self.assertIn("source", result)
        self.assertIn("source_weight", result)
        self.assertIn("type", result)
        self.assertEqual(result["type"], "policy")

    def test_nda_policy_loader_initialization(self):
        """测试NDA政策加载器初始化"""
        self.assertIsInstance(self.nda_loader, NDAPolicyLoader)
        self.assertIn("base_url", self.nda_loader.config)
        self.assertIn("policy_endpoint", self.nda_loader.config)

    def test_nbs_news_loader_initialization(self):
        """测试NBS新闻加载器初始化"""
        self.assertIsInstance(self.nbs_loader, NBSNewsLoader)
        self.assertIn("base_url", self.nbs_loader.config)
        self.assertIn("news_endpoint", self.nbs_loader.config)

    def test_signal_fuser_v2_support(self):
        """测试信号融合器V2支持"""
        # 测试NDA信号类型
        result = self.signal_fuser.fuse_signals(0.5, 0.3, "nda", "choppy")
        self.assertIsInstance(result, dict)
        self.assertIn("final_signal", result)
        self.assertIn("signal_contribution", result)

        # 测试NBS信号类型
        result = self.signal_fuser.fuse_signals(0.5, 0.3, "nbs", "trending")
        self.assertIsInstance(result, dict)
        self.assertIn("final_signal", result)
        self.assertIn("signal_contribution", result)

    def test_authoritative_source_weights(self):
        """测试权威源权重"""
        # 测试国家统计局权重
        weight = self.analyzer._get_source_weight("国家统计局")
        self.assertEqual(weight, 1.3)

        # 测试国家数据局权重
        weight = self.analyzer._get_source_weight("国家数据局")
        self.assertEqual(weight, 1.5)

        # 测试央行权重
        weight = self.analyzer._get_source_weight("央行")
        self.assertEqual(weight, 1.5)


if __name__ == "__main__":
    unittest.main()

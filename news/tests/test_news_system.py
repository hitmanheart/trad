"""
新闻政策分析系统端到端测试脚本

该脚本用于模拟和验证整个新闻分析到信号生成流程的功能，包括：
1.  **NewsPolicyAnalyzer**: 分析单条新闻并评估其潜在影响。
2.  **FeatureBus**: 聚合来自多个分析源的特征，并按时间对齐。
3.  **SignalFuser**: 将基础交易信号与新闻特征信号融合，生成最终交易决策。

测试将使用模拟（Mock）数据来确保组件的独立性和测试的确定性。
"""

import os
import sys
import unittest
from datetime import date, datetime
from unittest.mock import MagicMock

# 添加项目根目录到Python路径，以便导入自定义模块
# This allows us to import modules like `news.analyzers` from the project root.
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, "..", ".."))
sys.path.insert(0, project_root)


class TestNewsSystem(unittest.TestCase):
    """新闻分析系统集成测试"""

    def setUp(self):
        """初始化测试环境和模拟对象"""
        print(f"\n--- Running test: {self._testMethodName} ---")

    def test_news_policy_analyzer(self):
        """测试 NewsPolicyAnalyzer 的核心功能"""
        from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
        from news.analyzers.news_policy_baseloader import BaseNewsLoader
        from news.entity_relation_extractor import EntityRelationExtractor

        print("=== Testing NewsPolicyAnalyzer ===")

        # 1. 创建模拟的依赖
        mock_data_cache = MagicMock()
        mock_data_cache.get_cached_data.return_value = None
        mock_news_loader = MagicMock(spec=BaseNewsLoader)
        mock_entity_extractor = MagicMock(spec=EntityRelationExtractor)

        # 2. 实例化分析器，并注入模拟的依赖
        analyzer = NewsPolicyAnalyzer(
            news_loader=mock_news_loader,
            entity_extractor=mock_entity_extractor,
            data_cache=mock_data_cache,
        )

        # 3. 准备一条模拟新闻
        sample_news = {
            "title": "央行宣布降准，利好银行股",
            "content": "中国人民银行决定下调存款准备金率0.5个百分点，释放长期资金。",
            "source": "央行官网",
            "publish_time": datetime.now().isoformat(),
        }

        # 4. 执行影响评估
        impact_score = analyzer.assess_news_impact(sample_news)

        # 5. 验证结果
        self.assertIsInstance(impact_score, float)
        self.assertGreater(impact_score, 0, "预期为正面影响")
        print(f"News impact score: {impact_score:.4f}")
        print("NewsPolicyAnalyzer test completed.")

    def test_feature_bus(self):
        """测试 FeatureBus 的特征聚合与对齐功能"""
        from news.feature_bus import FeatureBus

        print("\n=== Testing FeatureBus ===")

        # 1. 实例化特征总线
        feature_bus = FeatureBus()

        # 2. 准备两组不同时间戳的特征数据
        features1 = [
            {"date": date(2023, 1, 1), "sentiment": 0.8},
            {"date": date(2023, 1, 3), "sentiment": 0.6},
        ]
        features2 = [
            {"date": date(2023, 1, 1), "importance": 0.9},
            {"date": date(2023, 1, 2), "importance": 0.7},
        ]

        # 3. 将特征注册到总线
        feature_bus.register_feature_set("sentiment_signal", features1)
        feature_bus.register_feature_set("importance_signal", features2)

        # 4. 执行聚合
        aligned_features = feature_bus.get_aligned_features()

        # 5. 验证结果
        self.assertIsInstance(aligned_features, list)
        self.assertEqual(len(aligned_features), 3)
        # 验证日期是否唯一且有序
        self.assertEqual(
            [f["date"] for f in aligned_features],
            [date(2023, 1, 1), date(2023, 1, 2), date(2023, 1, 3)],
        )
        # 验证数据是否正确合并
        self.assertAlmostEqual(aligned_features[0]["sentiment_signal"], 0.8)
        self.assertAlmostEqual(aligned_features[0]["importance_signal"], 0.9)
        self.assertIsNone(aligned_features[1]["sentiment_signal"], "缺失值应为 None")
        self.assertAlmostEqual(aligned_features[1]["importance_signal"], 0.7)

        print("Aligned features:", aligned_features)
        print("FeatureBus test completed.")

    def test_signal_fuser(self):
        """测试 SignalFuser 的信号融合与审计功能"""
        from news.signal_fuser import SignalFuser

        print("\n=== Testing SignalFuser ===")

        # 1. 实例化信号融合器
        fuser = SignalFuser()

        # 2. 定义输入信号
        base_signal = 0.5
        news_signal = 0.25
        market_regime = "trending"

        # 3. 执行信号融合
        result = fuser.fuse_signals(base_signal, news_signal, market_regime)

        # 4. 验证融合结果
        self.assertIn("final_signal", result)
        self.assertAlmostEqual(
            result["final_signal"], 0.5 + 0.25 * fuser.regime_weights.get(market_regime, 1.0)
        )
        print(f"Fused signal result: {result}")

        # 5. 验证审计日志
        logs = fuser.get_audit_logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["base_signal"], base_signal)
        print("SignalFuser test completed.")


def main():
    """运行所有测试的主函数"""
    print("Starting News Policy Analysis System Test Suite")
    print("=" * 70)

    suite = unittest.TestSuite()
    suite.addTest(unittest.makeSuite(TestNewsSystem))
    runner = unittest.TextTestRunner(verbosity=2)
    runner.run(suite)

    print("=" * 70)
    print("All tests completed!")


if __name__ == "__main__":
    main()

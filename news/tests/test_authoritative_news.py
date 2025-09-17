#!/usr/bin/env python3
"""
权威新闻V2加载器与分析器集成测试
"""

import os
import sys
import unittest
from datetime import date

import pandas as pd

# 将项目根目录添加到Python路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.loaders.cls_xinhua_loader import CLSXinhuaNewsLoader
from news.signal_fuser import SignalFuser


class MockDataCache:
    """模拟数据缓存，用于测试目的，不执行任何缓存操作。"""

    def get_cached_data(self, *args, **kwargs):
        return None

    def save_data_to_cache(self, *args, **kwargs):
        pass


class TestAuthoritativeNewsPipeline(unittest.TestCase):
    """测试权威新闻从加载到信号生成的完整流程。"""

    def setUp(self):
        """初始化测试所需组件。"""
        print("🚀 初始化测试环境...")
        self.loader = CLSXinhuaNewsLoader()
        self.analyzer = NewsPolicyAnalyzer(data_cache=MockDataCache())
        self.fuser = SignalFuser()

    def test_authoritative_news_pipeline(self):
        """测试完整的数据流：加载 -> 分析 -> 特征生成 -> 信号融合。"""
        print("▶️ 开始执行权威新闻完整数据流测试...")

        # 1. 加载新闻
        cls_news, xinhua_news = self.loader.load_news(use_cache=False)
        print(f"✅ 财联社新闻加载: {len(cls_news)} 条")
        print(f"✅ 新华社新闻加载: {len(xinhua_news)} 条")

        self.assertTrue(len(cls_news) > 0 or len(xinhua_news) > 0, "应至少加载到一种新闻源")

        # 2. 分析新闻影响
        print("🔍 分析新闻情感和影响...")
        features = []
        all_news = cls_news + xinhua_news

        for news in all_news:
            impact = self.analyzer.analyze(
                news["title"], news.get("content", ""), news["source"], news["date"]
            )
            features.append(
                {
                    "date": news["date"],
                    "symbol": "all",
                    "news_signal": impact.get("impact_score", 0),
                    "policy_signal": 0.0,  # 假设此流程不直接产生政策信号
                    "composite_signal": impact.get("impact_score", 0),
                }
            )

        if not features:
            print("⚠️ 没有从新闻生成任何特征，测试提前结束。")
            return

        features_df = pd.DataFrame(features)
        print(f"📊 生成特征: {len(features_df)} 条")

        # 3. 特征聚合
        aggregated = (
            features_df.groupby("date")
            .agg({"news_signal": "mean", "policy_signal": "mean", "composite_signal": "mean"})
            .reset_index()
        )
        print(f"🔄 特征聚合后: {len(aggregated)} 条")

        # 4. 信号融合
        print("🔀 信号融合...")
        fused_signals = []
        for _, row in aggregated.iterrows():
            fusion_result = self.fuser.fuse_signals(
                symbol="all",
                signals={"news": row["news_signal"]},
                context={"market_sentiment": 0.5},  # 假设中性市场情绪
            )
            fused_signals.append(
                {
                    "date": row["date"],
                    "symbol": "all",
                    "final_signal": fusion_result["final_signal"],
                    "signal_contribution": fusion_result["signal_contribution"],
                    "was_clipped": fusion_result["was_clipped"],
                }
            )

        fused_df = pd.DataFrame(fused_signals)
        print(f"📈 生成融合信号: {len(fused_df)} 条")

        # 5. 验证信号质量
        self.assertFalse(fused_df.empty, "融合信号结果不应为空")
        stats = fused_df.describe()
        print("📊 信号统计信息:")
        print(stats)

        for col in ["final_signal", "signal_contribution"]:
            if col in fused_df.columns:
                self.assertTrue(fused_df[col].abs().max() <= 1.0, f"{col} 的绝对值不应超过1.0")

        print("🎉 权威新闻V2加载器集成测试成功！")

    def test_market_impact_scenarios(self):
        """测试不同市场状态下的新闻影响评估。"""
        print("\n▶️ 开始执行市场状态影响场景测试...")

        scenarios = [
            {
                "market_state": "bull",
                "title": "央行降准释放流动性",
                "content": "...",
                "source": "新华社",
            },
            {
                "market_state": "bear",
                "title": "监管加强金融科技监管",
                "content": "...",
                "source": "财联社",
            },
        ]

        for scenario in scenarios:
            impact = self.analyzer.analyze(
                title=scenario["title"],
                content=scenario["content"],
                source=scenario["source"],
                publish_date=date.today(),
                context={"market_state": scenario["market_state"]},
            )
            print(
                f"📊 {scenario['market_state']} 市场: '{scenario['title']}' -> "
                f"情感={impact['sentiment_score']:.3f}, 影响={impact['impact_score']:.3f}"
            )
            self.assertIn("impact_score", impact)
            self.assertIsInstance(impact["impact_score"], float)

        print("🎉 市场状态影响场景测试成功！")


if __name__ == "__main__":
    print("=" * 70)
    print("               权威新闻V2加载器集成测试")
    print("=" * 70)
    unittest.main(verbosity=2)

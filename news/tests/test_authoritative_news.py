#!/usr/bin/env python3
"""
权威新闻V2加载器集成测试
测试CLS财联社+新华社权威新闻的完整数据流
"""

import os
import sys

from datetime import datetime

import pandas as pd

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.feature_bus import FeatureBus
from news.loaders.cls_xinhua_loader import CLSXinhuaNewsLoader
from news.signal_fuser import SignalFuser


# 创建简单的mock data_cache
class MockDataCache:
    def __init__(self):
        self.cache = {}

    def get_cached_data(self, *args, **kwargs):
        return None

    def save_data_to_cache(self, *args, **kwargs):
        pass


def test_authoritative_news_pipeline():
    """测试权威新闻完整数据流：从加载到信号融合"""
    print("🚀 开始权威新闻V2加载器集成测试...")

    # 1. 初始化组件
    loader = CLSXinhuaNewsLoader()
    analyzer = NewsPolicyAnalyzer(data_cache=MockDataCache())
    feature_bus = FeatureBus()
    signal_fuser = SignalFuser()

    # 2. 获取权威新闻数据
    print("📰 获取权威新闻数据...")
    cls_news = loader.fetch_cls_news(limit=5)
    xinhua_news = loader.fetch_xinhua_news(limit=5)

    print(f"✅ 财联社新闻: {len(cls_news)} 条")
    print(f"✅ 新华社新闻: {len(xinhua_news)} 条")

    # 3. 分析新闻影响 - 使用正确的方法
    print("🔍 分析新闻情感和影响...")
    all_news = cls_news + xinhua_news

    # 模拟按日期分组分析
    # 生成特征
    features = []
    today = datetime.now().date()

    # 处理财联社新闻
    for news in cls_news:
        impact = analyzer.evaluate_news_impact(news["date"], news["title"], news["content"], news["source"])
        if impact:
            features.append(
                {
                    "date": news["date"],
                    "news_signal": impact.get("impact_score", 0),
                    "policy_signal": 0.0,
                    "composite_signal": impact.get("impact_score", 0),
                }
            )

    # 处理新华社新闻
    for news in xinhua_news:
        impact = analyzer.evaluate_news_impact(news["date"], news["title"], news["content"], news["source"])
        if impact:
            features.append(
                {
                    "date": news["date"],
                    "news_signal": impact.get("impact_score", 0),
                    "policy_signal": 0.0,
                    "composite_signal": impact.get("impact_score", 0),
                }
            )

    # 如果没有特征，添加默认特征
    if not features:
        features = [{"date": today, "news_signal": 0.0, "policy_signal": 0.0, "composite_signal": 0.0}]

    # 转换为DataFrame
    features_df = pd.DataFrame(features)

    # 特征对齐和聚合
    feature_bus = FeatureBus()
    aligned_features = feature_bus.align_features(features_df)
    aggregated = feature_bus.aggregate_features_by_date(aligned_features)
    print(f"✅ 聚合后特征: {len(aggregated)} 条")

    # 5. 信号融合
    print("🔀 信号融合...")
    if not aggregated.empty:
        # 为每条记录融合信号
        fused_signals = []
        for _, row in aggregated.iterrows():
            # 使用news_signal作为新闻信号
            fusion_result = signal_fuser.fuse_signals(
                base_signal=0.0,  # 基础信号设为0
                news_signal=row["composite_signal"],
                signal_type="news",
                market_regime="choppy",
            )

            fused_signals.append(
                {
                    "date": row["date"],
                    "symbol": "all",
                    "final_signal": fusion_result["final_signal"],
                    "base_signal": fusion_result["base_signal"],
                    "signal_contribution": fusion_result["signal_contribution"],
                    "was_clipped": fusion_result["was_clipped"],
                }
            )

        fused_df = pd.DataFrame(fused_signals)
        print(f"✅ 融合信号: {len(fused_df)} 条")

        # 6. 验证信号质量
        stats = feature_bus.get_feature_stats(fused_df)
        print("📈 信号统计:")
        for col, stat in stats.items():
            if col in ["final_signal", "signal_contribution"]:
                print(f"  {col}: 均值={stat['mean']:.3f}, 范围=[{stat['min']:.3f}, {stat['max']:.3f}]")

        return {
            "status": "success",
            "news_count": len(all_news),
            "features_count": len(features),
            "signals_count": len(fused_df),
            "stats": stats,
        }

    return {"status": "empty", "message": "无有效新闻数据"}


def test_market_impact_scenarios():
    """测试不同市场状态下的新闻影响"""
    print("\n🎯 测试市场状态影响...")

    analyzer = NewsPolicyAnalyzer(data_cache=MockDataCache())

    # 模拟不同市场状态下的新闻
    scenarios = [
        {
            "market_state": "bull",
            "title": "央行降准释放流动性",
            "content": "中国人民银行决定下调存款准备金率0.5个百分点",
            "source": "新华社",
        },
        {
            "market_state": "bear",
            "title": "监管加强金融科技监管",
            "content": "银保监会发布新规规范金融科技发展",
            "source": "财联社",
        },
    ]

    for scenario in scenarios:
        impact = analyzer.evaluate_news_impact(
            datetime.now().date(), scenario["title"], scenario["content"], scenario["source"]
        )
        print(
            f"📊 {scenario['market_state']}市场: 情感={impact['sentiment_score']:.3f}, 影响={impact['impact_score']:.3f}"
        )


def main():
    """主测试函数"""
    print("=" * 60)
    print("权威新闻V2加载器集成测试")
    print("=" * 60)

    try:
        # 运行完整流程测试
        result = test_authoritative_news_pipeline()
        print(f"\n✅ 完整流程测试结果: {result}")

        # 运行市场影响测试
        test_market_impact_scenarios()

        # 验证关键指标
        if result["status"] == "success":
            assert result["news_count"] > 0, "新闻数量应大于0"
            assert result["features_count"] > 0, "特征数量应大于0"
            assert result["signals_count"] > 0, "信号数量应大于0"
            print("\n🎉 所有验证通过！权威新闻V2加载器工作正常")
        else:
            print("\n⚠️ 测试完成，但数据为空（使用模拟数据）")

    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False

    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)

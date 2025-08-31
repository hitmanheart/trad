#!/usr/bin/env python3

"""
新闻政策分析系统测试脚本
用于验证NewsPolicyAnalyzer、FeatureBus和SignalFuser的功能
"""

import os
import sys

from datetime import date

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.feature_bus import FeatureBus
from news.signal_fuser import SignalFuser


def test_news_policy_analyzer():
    """测试NewsPolicyAnalyzer类"""
    print("=== 测试NewsPolicyAnalyzer ===")

    # 创建一个简单的mock data_cache
    class MockDataCache:
        def __init__(self):
            self.cache = {}

        def get_cached_data(self, *args, **kwargs):
            return None

        def save_data_to_cache(self, *args, **kwargs):
            pass

    # 创建NewsPolicyAnalyzer实例
    analyzer = NewsPolicyAnalyzer(data_cache=MockDataCache())

    # 测试情感分析
    text = "股市大涨，投资者信心增强"
    sentiment = analyzer.analyze_news_sentiment(text)
    print(f"情感分析结果: {sentiment}")

    # 测试关键词强度计算
    test_text = "白酒行业迎来发展机遇，茅台股价上涨"
    strengths = analyzer._calculate_keyword_strength(test_text)
    print(f"关键词强度: {strengths}")

    # 测试来源权重获取
    weight = analyzer._get_source_weight("央视")
    print(f"央视权重: {weight}")

    # 测试新闻影响评估
    news_date = date.today()
    title = "测试新闻标题"
    content = "测试新闻内容，包含一些关键词如白酒、茅台等"
    source = "央视"

    result = analyzer.evaluate_news_impact(news_date, title, content, source)
    print(f"新闻影响评估: {result}")

    print("NewsPolicyAnalyzer测试完成\n")


def test_feature_bus():
    """测试FeatureBus类"""
    print("=== 测试FeatureBus ===")

    feature_bus = FeatureBus()

    # 测试特征对齐
    features = [
        {"date": date(2023, 1, 1), "value": 1.0},
        {"date": date(2023, 1, 3), "value": 3.0},
        {"date": date(2023, 1, 5), "value": 5.0},
    ]
    target_dates = [date(2023, 1, 1), date(2023, 1, 2), date(2023, 1, 3), date(2023, 1, 4), date(2023, 1, 5)]

    result = feature_bus.align_features_to_dates(features, target_dates)
    print(f"特征对齐结果:\n{result}")

    # 测试特征聚合
    features = [
        {"date": date(2023, 1, 1), "value1": 1.0, "value2": 2.0},
        {"date": date(2023, 1, 1), "value1": 3.0, "value2": 4.0},
        {"date": date(2023, 1, 2), "value1": 5.0, "value2": 6.0},
    ]

    result = feature_bus.aggregate_features_by_date(features)
    print(f"特征聚合结果:\n{result}")

    print("FeatureBus测试完成\n")


def test_signal_fuser():
    """测试SignalFuser类"""
    print("=== 测试SignalFuser ===")

    signal_fuser = SignalFuser()

    # 测试信号融合
    base_signal = 0.5
    news_signal = 0.3
    result = signal_fuser.fuse_signals(base_signal, news_signal, "choppy")

    print(f"信号融合结果: {result}")

    # 测试审计日志
    logs = signal_fuser.get_audit_logs()
    print(f"审计日志: {logs}")

    print("SignalFuser测试完成\n")


def main():
    """主函数"""
    print("新闻政策分析系统测试开始")
    print("=" * 50)

    try:
        test_news_policy_analyzer()
        test_feature_bus()
        test_signal_fuser()

        print("=" * 50)
        print("所有测试完成!")
    except Exception as e:
        print(f"测试过程中出现错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()

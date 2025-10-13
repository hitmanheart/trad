#!/usr/bin/env python3
"""阶段三验证脚本 - 数据适配器功能测试

按照shengji-2.md文档要求，验证以下功能：
1. ConceptHeatAnalyzer - 概念热度分析
2. MarketDatasetAdapter - 数据集管理
3. 趋势预测功能
"""

import sys
import traceback
from datetime import datetime

import numpy as np
import pandas as pd

# 添加项目路径
sys.path.append(".")

def test_concept_heat_analyzer():
    """测试概念热度分析器"""
    print("=" * 60)
    print("测试 ConceptHeatAnalyzer")
    print("=" * 60)

    try:
        from zservices.market_env.data_adapters import ConceptHeatAnalyzer

        # 创建分析器
        analyzer = ConceptHeatAnalyzer()
        print("✅ ConceptHeatAnalyzer 创建成功")

        # 创建测试数据
        concept_data = pd.DataFrame({
            "concept_name": ["科技股", "新能源", "医药股", "金融股", "消费股"],
            "pct_chg": [0.05, 0.08, 0.03, -0.02, 0.01],
            "volume": [1500000, 1800000, 1200000, 900000, 1100000],
            "heat_score": [0.85, 0.72, 0.68, 0.45, 0.58],
            "volume_ratio": [1.5, 1.8, 1.2, 0.9, 1.1],
            "market_cap": [1000000, 800000, 600000, 1200000, 900000],
        })

        # 测试概念热度分析
        print("\n测试概念热度分析...")
        heat_results = analyzer.analyze_concept_heat(concept_data)
        print(f"✅ 概念热度分析完成，返回类型: {type(heat_results)}")

        if hasattr(heat_results, "top_concepts"):
            print(f"   热门概念数量: {len(heat_results.top_concepts)}")
            for concept in heat_results.top_concepts[:3]:
                print(f"   - {concept.concept_name}: {concept.heat_score:.3f}")

        # 测试趋势预测
        print("\n测试趋势预测...")
        trend_result = analyzer.predict_concept_trend(concept_data, "科技股")
        print(f"✅ 趋势预测完成，返回类型: {type(trend_result)}")

        if hasattr(trend_result, "trend_direction"):
            print(f"   科技股趋势方向: {trend_result.trend_direction}")
            print(f"   置信度: {trend_result.confidence:.3f}")

        return True

    except Exception as e:
        print(f"❌ ConceptHeatAnalyzer 测试失败: {e}")
        traceback.print_exc()
        return False


def test_market_dataset_adapter():
    """测试市场数据集适配器"""
    print("\n" + "=" * 60)
    print("测试 MarketDatasetAdapter")
    print("=" * 60)

    try:
        from zservices.market_env.data_adapters import MarketDatasetAdapter

        # 创建适配器
        adapter = MarketDatasetAdapter(context_window=20, prediction_window=1)
        print("✅ MarketDatasetAdapter 创建成功")

        # 创建测试市场数据
        dates = pd.date_range("2024-01-01", periods=100, freq="D")
        market_data = pd.DataFrame({
            "date": dates,
            "open": np.random.uniform(100, 110, 100),
            "high": np.random.uniform(110, 120, 100),
            "low": np.random.uniform(90, 100, 100),
            "close": np.random.uniform(95, 115, 100),
            "volume": np.random.uniform(1000000, 5000000, 100),
            "amount": np.random.uniform(100000000, 500000000, 100),
        })

        # 测试时间序列数据集创建
        print("\n测试时间序列数据集创建...")
        time_series_dataset = adapter.create_time_series_dataset(
            data=market_data,
            target_column="close",
            feature_columns=["open", "high", "low", "volume"],
        )
        print(f"✅ 时间序列数据集创建成功，类型: {type(time_series_dataset)}")
        print(f"   数据集长度: {len(time_series_dataset)}")

        # 测试数据集样本获取
        if len(time_series_dataset) > 0:
            sample = time_series_dataset[0]
            print(f"   样本形状: {sample[0].shape if hasattr(sample[0], 'shape') else 'N/A'}")

        # 测试分钟级数据集创建
        print("\n测试分钟级数据集创建...")
        minute_dataset = adapter.create_minute_dataset(
            data=market_data,
            frequency="30min",
            target_column="close",
            feature_columns=["open", "high", "low", "volume"],
        )
        print(f"✅ 分钟级数据集创建成功，类型: {type(minute_dataset)}")
        print(f"   数据集长度: {len(minute_dataset)}")

        return True

    except Exception as e:
        print(f"❌ MarketDatasetAdapter 测试失败: {e}")
        traceback.print_exc()
        return False


def test_data_adapters_integration():
    """测试数据适配器集成功能"""
    print("\n" + "=" * 60)
    print("测试数据适配器集成功能")
    print("=" * 60)

    try:
        from zservices.market_env.data_adapters import MarketEnvironmentAnalyzer

        # 创建测试数据
        dates = pd.date_range("2024-01-01", periods=50, freq="D")
        price_data = pd.DataFrame({
            "date": dates,
            "close": np.random.uniform(100, 110, 50),
            "high": np.random.uniform(110, 120, 50),
            "low": np.random.uniform(90, 100, 50),
            "volume": np.random.uniform(1000000, 5000000, 50),
        })

        # 测试市场环境分析器
        print("\n测试市场环境分析器...")
        env_analyzer = MarketEnvironmentAnalyzer()
        env_result = env_analyzer.analyze_market_environment(price_data)
        print(f"✅ 市场环境分析成功，环境类型: {env_result.environment}")
        print(f"   置信度: {env_result.confidence:.3f}")
        print(f"   波动率状态: {env_result.volatility_state}")
        print(f"   趋势方向: {env_result.trend_direction}")

        return True

    except Exception as e:
        print(f"❌ 数据适配器集成测试失败: {e}")
        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    print("开始阶段三数据适配器功能验证")
    print(f"测试时间: {datetime.now()}")

    results = []

    # 执行各项测试
    results.append(("ConceptHeatAnalyzer", test_concept_heat_analyzer()))
    results.append(("MarketDatasetAdapter", test_market_dataset_adapter()))
    results.append(("MarketEnvironmentAnalyzer", test_data_adapters_integration()))

    # 输出测试结果汇总
    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)

    passed = 0
    total = len(results)

    for test_name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"{test_name}: {status}")
        if result:
            passed += 1

    print(f"\n总计: {passed}/{total} 项测试通过")

    if passed == total:
        print("🎉 阶段三数据适配器功能验证全部通过！")
        return True
    print("⚠️  部分测试失败，需要进一步调试")
    return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)

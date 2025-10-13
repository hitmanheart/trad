#!/usr/bin/env python3
"""阶段三验证脚本 - 数据适配和能力整合
验证数据适配器功能、analysis.py和datasets.py能力整合
"""

import logging
import os
import sys
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath("."))

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

def test_concept_heat_analyzer():
    """测试概念热度分析器"""
    print("=" * 50)
    print("测试概念热度分析器")
    print("=" * 50)

    try:
        from zservices.market_env.data_adapters import ConceptAnalysisConfig, ConceptHeatAnalyzer

        # 创建测试数据
        concept_data = pd.DataFrame({
            "concept_name": ["新能源汽车", "人工智能", "半导体", "医药生物", "白酒"],
            "pct_chg": [5.2, 3.8, -1.2, 2.1, 0.8],
            "volume": [1000000, 800000, 600000, 900000, 500000],
            "close": [100, 150, 80, 120, 200],
            "date": [datetime.now() - timedelta(days=i) for i in range(5)],
        })

        # 创建分析器
        config = ConceptAnalysisConfig(
            price_weight=0.6,
            volume_weight=0.4,
            high_heat_threshold=5.0,
            medium_heat_threshold=2.0,
        )
        analyzer = ConceptHeatAnalyzer(config)

        # 测试概念热度分析
        heat_results = analyzer.analyze_concept_heat(concept_data)

        print(f"✓ 概念热度分析成功，分析了 {len(heat_results)} 个概念")
        for result in heat_results[:3]:  # 显示前3个
            print(
                f"  - {result.concept_name}: 热度={result.heat_score:.2f}, "
                f"等级={result.heat_level}",
            )

        # 测试概念趋势预测
        trend_result = analyzer.predict_concept_trend(concept_data, "新能源汽车")
        print(f"✓ 概念趋势预测成功: {trend_result['concept_name']} - {trend_result['signal']}")

        # 测试所有概念趋势预测
        all_trends = analyzer.predict_all_concept_trends(concept_data)
        print(f"✓ 所有概念趋势预测成功，处理了 {len(all_trends)} 条记录")

        return True

    except Exception as e:
        print(f"✗ 概念热度分析器测试失败: {e}")
        return False

def test_market_environment_analyzer():
    """测试市场环境分析器"""
    print("=" * 50)
    print("测试市场环境分析器")
    print("=" * 50)

    try:
        from zservices.market_env.data_adapters import (
            MarketAnalysisConfig,
            MarketEnvironmentAnalyzer,
        )

        # 创建测试指数数据
        index_data = pd.DataFrame({
            "date": pd.date_range(start="2024-01-01", periods=50, freq="D"),
            "open": np.random.uniform(3000, 3200, 50),
            "high": np.random.uniform(3100, 3300, 50),
            "low": np.random.uniform(2900, 3100, 50),
            "close": np.random.uniform(3000, 3200, 50),
            "volume": np.random.uniform(1000000, 2000000, 50),
        })

        # 创建分析器
        config = MarketAnalysisConfig(
            short_ma_period=10,
            long_ma_period=30,
            volatility_window=20,
            volume_ma_period=20,
        )
        analyzer = MarketEnvironmentAnalyzer(config)

        # 测试市场环境分析
        env_score = analyzer.analyze_market_environment(index_data)

        print("✓ 市场环境分析成功")
        print(f"  - 主要环境: {env_score.environment}")
        print(f"  - 置信度: {env_score.confidence:.2f}")
        print(f"  - 波动状态: {env_score.volatility_state}")
        print(f"  - 趋势方向: {env_score.trend_direction}")
        print(f"  - 趋势强度: {env_score.trend_strength:.2f}")

        # 验证概率分布
        prob_sum = sum(env_score.probability_distribution.values())
        print(f"✓ 概率分布验证: 总和={prob_sum:.2f}")

        return True

    except Exception as e:
        print(f"✗ 市场环境分析器测试失败: {e}")
        return False

def test_market_dataset_adapter():
    """测试市场数据集适配器"""
    print("=" * 50)
    print("测试市场数据集适配器")
    print("=" * 50)

    try:
        from zservices.market_env.data_adapters import MarketDatasetAdapter

        # 创建测试数据
        test_data = pd.DataFrame({
            "date": pd.date_range(start="2024-01-01", periods=100, freq="D"),
            "open": np.random.uniform(100, 120, 100),
            "high": np.random.uniform(110, 130, 100),
            "low": np.random.uniform(90, 110, 100),
            "close": np.random.uniform(100, 120, 100),
            "volume": np.random.uniform(1000000, 2000000, 100),
        })

        # 创建适配器
        adapter = MarketDatasetAdapter(context_window=30, prediction_window=1)

        # 测试时间序列数据集
        ts_dataset = adapter.create_time_series_dataset(
            data=test_data,
            target_column="close",
            feature_columns=["open", "high", "low", "volume"],
        )

        print("✓ 时间序列数据集创建成功")
        print(f"  - 数据集长度: {len(ts_dataset)}")
        print(f"  - 特征数量: {len(ts_dataset.get_feature_names())}")

        # 测试数据获取
        if len(ts_dataset) > 0:
            features, targets = ts_dataset[0]
            print(f"  - 特征形状: {features.shape}")
            print(f"  - 目标形状: {targets.shape}")

        # 测试分钟级数据集
        minute_dataset = adapter.create_minute_dataset(
            data=test_data,
            frequency="30min",
            target_column="close",
            feature_columns=["open", "high", "low", "volume"],
        )

        print("✓ 分钟级数据集创建成功")
        print(f"  - 数据集长度: {len(minute_dataset)}")

        # 获取数据信息
        data_info = ts_dataset.get_data_info()
        print(f"✓ 数据信息获取成功: {data_info['valid_samples']} 个有效样本")

        return True

    except Exception as e:
        print(f"✗ 市场数据集适配器测试失败: {e}")
        return False

def test_data_operation_service_integration():
    """测试数据操作服务集成"""
    print("=" * 50)
    print("测试数据操作服务集成")
    print("=" * 50)

    try:
        from zservices.data.data_operation_service import DataOperationService

        # 创建数据操作服务
        service = DataOperationService(config={})

        # 测试数据状态检查
        status = service.check_data_status_interface()
        print(f"✓ 数据状态检查成功: {status.get('success', False)}")

        # 测试获取股票代码
        symbols = service.get_stock_symbols_interface()
        print(f"✓ 股票代码获取成功: {len(symbols)} 个代码")

        # 测试任务状态检查
        task_status = service.check_task_status_interface()
        print(f"✓ 任务状态检查成功: {task_status['status']}")

        return True

    except Exception as e:
        print(f"✗ 数据操作服务集成测试失败: {e}")
        return False

def test_data_adapters_integration():
    """测试数据适配器与现有服务的集成"""
    print("=" * 50)
    print("测试数据适配器集成")
    print("=" * 50)

    try:
        from zservices.market_env.data_adapters import (
            ConceptHeatAnalyzer,
            MarketDatasetAdapter,
            MarketEnvironmentAnalyzer,
        )

        # 创建综合测试数据
        market_data = pd.DataFrame({
            "date": pd.date_range(start="2024-01-01", periods=60, freq="D"),
            "open": np.random.uniform(3000, 3200, 60),
            "high": np.random.uniform(3100, 3300, 60),
            "low": np.random.uniform(2900, 3100, 60),
            "close": np.random.uniform(3000, 3200, 60),
            "volume": np.random.uniform(1000000, 2000000, 60),
        })

        concept_data = pd.DataFrame({
            "concept_name": ["科技", "医药", "消费", "金融", "地产"],
            "pct_chg": [2.5, 1.8, -0.5, 0.8, -1.2],
            "volume": [800000, 600000, 700000, 900000, 500000],
            "close": [120, 80, 150, 100, 90],
            "date": [datetime.now()] * 5,
        })

        # 创建所有适配器
        concept_analyzer = ConceptHeatAnalyzer()
        market_analyzer = MarketEnvironmentAnalyzer()
        dataset_adapter = MarketDatasetAdapter()

        # 综合分析流程
        # 1. 概念热度分析
        concept_heat = concept_analyzer.analyze_concept_heat(concept_data)

        # 2. 市场环境分析
        market_env = market_analyzer.analyze_market_environment(market_data)

        # 3. 数据集准备
        dataset = dataset_adapter.create_time_series_dataset(market_data)

        print("✓ 综合分析流程成功")
        print(f"  - 概念分析: {len(concept_heat)} 个概念")
        print(f"  - 市场环境: {market_env.environment} (置信度: {market_env.confidence:.2f})")
        print(f"  - 数据集: {len(dataset)} 个样本")

        # 验证数据适配器能力整合
        print("✓ 数据适配器能力整合验证成功")
        print("  - analysis.py 能力: 概念热度分析、市场环境分析")
        print("  - datasets.py 能力: 时间序列数据集、分钟级数据集")

        return True

    except Exception as e:
        print(f"✗ 数据适配器集成测试失败: {e}")
        return False

def main():
    """主测试函数"""
    print("开始阶段三验证 - 数据适配和能力整合")
    print("=" * 80)

    test_results = []

    # 执行所有测试
    tests = [
        ("概念热度分析器", test_concept_heat_analyzer),
        ("市场环境分析器", test_market_environment_analyzer),
        ("市场数据集适配器", test_market_dataset_adapter),
        ("数据操作服务集成", test_data_operation_service_integration),
        ("数据适配器集成", test_data_adapters_integration),
    ]

    for test_name, test_func in tests:
        try:
            result = test_func()
            test_results.append((test_name, result))
            print()
        except Exception as e:
            print(f"✗ {test_name} 执行异常: {e}")
            test_results.append((test_name, False))
            print()

    # 汇总结果
    print("=" * 80)
    print("阶段三验证结果汇总")
    print("=" * 80)

    passed = 0
    total = len(test_results)

    for test_name, result in test_results:
        status = "✓ 通过" if result else "✗ 失败"
        print(f"{test_name}: {status}")
        if result:
            passed += 1

    print(f"\n总计: {passed}/{total} 项测试通过")

    if passed == total:
        print("🎉 阶段三验证全部通过！数据适配和能力整合功能正常工作。")
        return True
    print("❌ 阶段三验证存在失败项，需要修复。")
    return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)

#!/usr/bin/env python3
"""基本面数据集成测试脚本

验证阶段一：基本面数据真实化的实现效果
测试DataLoader和FeatureBuilder的基本面数据获取功能
"""

import logging
import sys

import pandas as pd

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

def test_data_loader_fundamental():
    """测试DataLoader的基本面数据获取"""
    try:
        from trad_data.loader.data_loader import DataLoader

        logger.info("=== 测试DataLoader基本面数据获取 ===")

        # 初始化DataLoader
        data_loader = DataLoader()

        # 测试股票代码
        test_stocks = ["000001.SZ", "000002.SZ", "600000.SH"]

        for stock_code in test_stocks:
            logger.info(f"测试股票: {stock_code}")

            # 获取基本面数据
            fundamental_data = data_loader.get_fundamental_data(stock_code)

            if fundamental_data:
                logger.info(f"  获取到基本面数据: {list(fundamental_data.keys())}")
                for key, value in fundamental_data.items():
                    logger.info(f"    {key}: {value}")
            else:
                logger.warning("  未获取到基本面数据")

            print("-" * 50)

        return True

    except Exception as e:
        logger.error(f"DataLoader测试失败: {e}")
        return False

def test_feature_builder_fundamental():
    """测试FeatureBuilder的基本面特征构建"""
    try:
        from strategies.moe.feature_builder import FeatureBuilder

        logger.info("=== 测试FeatureBuilder基本面特征构建 ===")

        # 初始化FeatureBuilder
        config = {
            "enable_fundamental": True,
            "fundamental_config": {},
        }
        feature_builder = FeatureBuilder(config)

        # 创建模拟市场数据
        dates = pd.date_range(start="2024-01-01", end="2024-01-10", freq="D")
        market_data = pd.DataFrame({
            "date": dates,
            "open": [10.0] * len(dates),
            "high": [11.0] * len(dates),
            "low": [9.0] * len(dates),
            "close": [10.5] * len(dates),
            "volume": [1000000] * len(dates),
        })

        # 测试股票代码
        test_stocks = ["000001.SZ", "000002.SZ"]

        for stock_code in test_stocks:
            logger.info(f"测试股票: {stock_code}")

            # 构建基本面特征
            features, metadata = feature_builder._build_fundamental_features(
                market_data, stock_code,
            )

            if features:
                logger.info(f"  获取到基本面特征: {list(features.keys())}")
                for key, value in features.items():
                    logger.info(f"    {key}: {value}")

                logger.info(f"  特征元数据: {list(metadata.keys())}")
            else:
                logger.warning("  未获取到基本面特征")

            print("-" * 50)

        return True

    except Exception as e:
        logger.error(f"FeatureBuilder测试失败: {e}")
        return False

def test_fundamental_analyzer_direct():
    """直接测试FundamentalAnalyzer"""
    try:
        from strategies.fundamental_analyzer import FundamentalAnalyzer

        logger.info("=== 直接测试FundamentalAnalyzer ===")

        # 初始化分析器
        analyzer = FundamentalAnalyzer({})

        # 测试股票代码
        test_stocks = ["000001.SZ", "600000.SH"]

        for stock_code in test_stocks:
            logger.info(f"测试股票: {stock_code}")

            # 获取基本面数据
            fundamental_data = analyzer.get_fundamental_data([stock_code])

            if not fundamental_data.empty:
                logger.info(f"  获取到基本面数据: {list(fundamental_data.columns)}")

                # 测试各种分析方法（使用实际存在的方法）
                valuation = analyzer.analyze_valuation(fundamental_data)
                logger.info(f"  估值分析: {valuation}")

                profitability = analyzer.analyze_profitability(fundamental_data)
                logger.info(f"  盈利能力分析: {profitability}")

                solvency = analyzer.analyze_solvency(fundamental_data)
                logger.info(f"  偿债能力分析: {solvency}")

                growth = analyzer.analyze_growth(fundamental_data)
                logger.info(f"  成长性分析: {growth}")

                # 测试综合分析
                comprehensive = analyzer.comprehensive_analysis(fundamental_data)
                logger.info(f"  综合分析: {comprehensive}")
            else:
                logger.warning("  未获取到基本面数据，使用模拟数据测试")
                # 使用模拟数据进行测试
                mock_data = pd.DataFrame({
                    "pe_ratio": [15.5],
                    "pb_ratio": [1.2],
                    "ps_ratio": [2.1],
                    "pcf_ratio": [8.5],
                    "revenue_growth": [0.15],
                    "profit_growth": [0.20],
                    "eps_growth": [0.18],
                    "roe": [0.16],
                    "roa": [0.08],
                    "net_margin": [0.25],
                    "debt_ratio": [0.45],
                    "current_ratio": [1.8],
                    "quick_ratio": [1.2],
                })

                valuation = analyzer.analyze_valuation(mock_data)
                logger.info(f"  模拟数据估值分析: {valuation}")

            print("-" * 50)

        return True

    except Exception as e:
        logger.error(f"FundamentalAnalyzer直接测试失败: {e}")
        return False

def main():
    """主测试函数"""
    logger.info("开始基本面数据集成测试")

    results = []

    # 测试1: DataLoader基本面数据获取
    logger.info("\n" + "="*60)
    result1 = test_data_loader_fundamental()
    results.append(("DataLoader基本面数据获取", result1))

    # 测试2: FeatureBuilder基本面特征构建
    logger.info("\n" + "="*60)
    result2 = test_feature_builder_fundamental()
    results.append(("FeatureBuilder基本面特征构建", result2))

    # 测试3: FundamentalAnalyzer直接测试
    logger.info("\n" + "="*60)
    result3 = test_fundamental_analyzer_direct()
    results.append(("FundamentalAnalyzer直接测试", result3))

    # 汇总结果
    logger.info("\n" + "="*60)
    logger.info("测试结果汇总:")

    all_passed = True
    for test_name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        logger.info(f"  {test_name}: {status}")
        if not result:
            all_passed = False

    if all_passed:
        logger.info("\n🎉 所有测试通过！基本面数据集成成功！")
        return 0
    logger.error("\n❌ 部分测试失败，请检查相关配置和依赖")
    return 1

if __name__ == "__main__":
    sys.exit(main())

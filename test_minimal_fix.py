#!/usr/bin/env python3

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))


import pandas as pd


def test_multiindex_fix():
    """测试MultiIndex修复"""
    print("=== 测试MultiIndex修复 ===")

    try:
        from core.data.structures import MarketData

        # 创建测试数据 - 模拟autogen evaluator中的数据合并方式
        # 模拟多个股票的数据
        dates = pd.to_datetime(['2023-01-01', '2023-01-02', '2023-01-03'])

        # 模拟load_data返回的单个股票数据
        stock1_data = pd.DataFrame({
            'close': [100, 102, 105],
            'volume': [1000, 1100, 1200]
        }, index=dates)

        stock2_data = pd.DataFrame({
            'close': [50, 51, 52],
            'volume': [2000, 2100, 2200]
        }, index=dates)

        # 模拟evaluator中的数据合并方式（修复前）
        print("1. 测试修复后的数据合并方式...")
        all_data = {'600519': stock1_data, '000001': stock2_data}
        backtest_data = pd.concat(all_data.values(), keys=all_data.keys(), axis=1)
        print(f"合并后的列结构: {backtest_data.columns}")
        print(f"列索引类型: {type(backtest_data.columns)}")

        # 创建MarketData实例
        market_data = MarketData(data=backtest_data)
        print(f"✅ MarketData创建成功，资产: {market_data.assets}")

        # 测试iter_dates方法
        print("2. 测试iter_dates方法...")
        snapshots = list(market_data.iter_dates())
        print(f"✅ iter_dates成功，生成{len(snapshots)}个快照")
        print(f"示例快照: {snapshots[0][1]}")

        return True

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_single_strategy_evaluation():
    """测试单个策略评估"""
    print("\n=== 测试单个策略评估 ===")

    try:
        import json

        from autogen.evaluator import StrategyEvaluator
        from autogen.generator import StrategyGenerator
        from backtest.engine.backtest_engine import BacktestEngine

        # 加载搜索空间
        with open('autogen/search_space.json') as f:
            search_space = json.load(f)

        # 初始化组件
        generator = StrategyGenerator(search_space)
        backtest_engine = BacktestEngine()
        evaluator = StrategyEvaluator(backtest_engine)

        # 生成策略
        strategy_config = generator.generate("test_fix_strategy")
        print(f"✅ 策略生成成功: {strategy_config['name']}")

        # 尝试评估
        print("开始策略评估...")
        performance = evaluator.evaluate(strategy_config, '2023-01-01', '2023-01-15')

        print("✅ 策略评估完成!")
        print(f"总回报: {performance['total_return']:.2%}")
        print(f"夏普比率: {performance['sharpe_ratio']:.2f}")

        # 检查是否是-100%回报率
        if performance['total_return'] == -1.0:
            print("⚠️ 仍然返回-100%回报率")
            return False
        else:
            print("🎉 回报率正常，问题已修复!")
            return True

    except Exception as e:
        print(f"❌ 策略评估失败: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    print("开始最小化测试...")

    test1 = test_multiindex_fix()
    test2 = test_single_strategy_evaluation()

    if test1 and test2:
        print("\n🎉 所有测试通过！unstack问题已完全修复！")
    else:
        print("\n❌ 部分测试失败")

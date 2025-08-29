#!/usr/bin/env python3

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import json
import logging

from datetime import datetime

import pandas as pd

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_unstack_fix():
    """测试unstack问题的修复"""
    logger.info("=== 测试unstack问题修复 ===")

    try:
        # 1. 测试evaluator的修复
        logger.info("1. 测试StrategyEvaluator修复...")

        from autogen.evaluator import StrategyEvaluator
        from autogen.generator import StrategyGenerator
        from backtest.engine.backtest_engine import BacktestEngine

        # 加载搜索空间
        with open('autogen/search_space.json') as f:
            search_space = json.load(f)

        generator = StrategyGenerator(search_space)
        backtest_engine = BacktestEngine()
        evaluator = StrategyEvaluator(backtest_engine)

        logger.info("✅ 组件初始化成功")

        # 2. 生成一个测试策略
        strategy_id = f"test_unstack_fix_{datetime.now().strftime('%H%M%S')}"
        strategy_config = generator.generate(strategy_id)
        logger.info(f"✅ 策略生成成功: {strategy_config['name']}")

        # 3. 测试评估器
        logger.info("测试策略评估...")
        start_date = '2023-01-01'
        end_date = '2023-01-31'  # 短期测试

        performance = evaluator.evaluate(strategy_config, start_date, end_date)
        logger.info(f"✅ 策略评估成功: {performance}")

        # 检查是否还是-100%回报率
        total_return = performance.get('total_return', -1.0)
        if total_return == -1.0:
            logger.warning("⚠️ 仍然返回-100%回报率，可能有其他问题")
            return False
        else:
            logger.info(f"🎉 策略回报率正常: {total_return:.2%}")
            return True

    except Exception as e:
        logger.error(f"❌ 测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def test_market_data_structures():
    """测试MarketData类对不同数据结构的处理"""
    logger.info("=== 测试MarketData类数据结构处理 ===")

    try:
        from core.data.structures import MarketData

        # 测试1: MultiIndex数据
        logger.info("1. 测试MultiIndex数据...")
        dates = pd.to_datetime(['2023-01-01', '2023-01-02', '2023-01-03'])
        data_multi = {
            ('600519', 'close'): [100, 102, 105],
            ('600519', 'volume'): [1000, 1100, 1200],
            ('000001', 'close'): [50, 51, 52],
            ('000001', 'volume'): [2000, 2100, 2200]
        }
        df_multi = pd.DataFrame(data_multi, index=dates)
        df_multi.columns = pd.MultiIndex.from_tuples(df_multi.columns)

        market_data_multi = MarketData(df_multi)
        logger.info(f"✅ MultiIndex数据初始化成功，资产: {market_data_multi.assets}")

        # 测试iter_dates
        snapshots = list(market_data_multi.iter_dates())
        logger.info(f"✅ MultiIndex iter_dates成功，生成{len(snapshots)}个快照")
        logger.info(f"示例快照: {snapshots[0][1]}")

        # 测试2: 单层索引数据
        logger.info("2. 测试单层索引数据...")
        data_single = {
            '600519': [100, 102, 105],
            '000001': [50, 51, 52]
        }
        df_single = pd.DataFrame(data_single, index=dates)

        market_data_single = MarketData(df_single)
        logger.info(f"✅ 单层索引数据初始化成功，资产: {market_data_single.assets}")

        # 测试iter_dates
        snapshots_single = list(market_data_single.iter_dates())
        logger.info(f"✅ 单层索引 iter_dates成功，生成{len(snapshots_single)}个快照")
        logger.info(f"示例快照: {snapshots_single[0][1]}")

        return True

    except Exception as e:
        logger.error(f"❌ MarketData测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def test_autogen_complete_flow():
    """测试完整的autogen流程"""
    logger.info("=== 测试完整autogen流程 ===")

    try:
        # 模拟run_autogen.py的流程
        from autogen.evaluator import StrategyEvaluator
        from autogen.generator import StrategyGenerator
        from backtest.engine.backtest_engine import BacktestEngine

        # 加载搜索空间
        with open('autogen/search_space.json') as f:
            search_space = json.load(f)

        generator = StrategyGenerator(search_space)
        backtesting_engine = BacktestEngine()
        evaluator = StrategyEvaluator(backtesting_engine)

        # 定义回测周期
        start_date = '2023-01-01'
        end_date = '2023-01-31'  # 短期测试避免数据问题

        # 生成和评估2个策略
        num_strategies_to_generate = 2
        evaluation_results = []

        for i in range(num_strategies_to_generate):
            strategy_id = f"UnstackTest_{datetime.now().strftime('%Y%m%d%H%M%S')}_{i}"
            logger.info(f"[{i+1}/{num_strategies_to_generate}] 生成策略: {strategy_id}")

            # 生成策略配置
            strategy_config = generator.generate(strategy_id)
            logger.info("策略配置生成完毕")

            # 评估策略
            logger.info(f"评估策略: {strategy_id}...")
            try:
                performance = evaluator.evaluate(strategy_config, start_date, end_date)
                logger.info(f"策略评估完成: {performance}")
                evaluation_results.append({
                    'strategy_id': strategy_id,
                    'config': strategy_config,
                    'performance': performance
                })
            except Exception as e:
                logger.error(f"评估策略 {strategy_id} 时发生错误: {e}")

        # 分析结果
        if evaluation_results:
            logger.info("\n--- 策略评估结果 ---")
            success_count = 0
            for result in evaluation_results:
                perf = result['performance']
                total_return = perf.get('total_return', -1.0)
                sharpe_ratio = perf.get('sharpe_ratio', 0.0)
                max_drawdown = perf.get('max_drawdown', 0.0)

                logger.info(f"策略 ID: {result['strategy_id']}")
                logger.info(f"  总回报: {total_return:.2%}")
                logger.info(f"  夏普比率: {sharpe_ratio:.2f}")
                logger.info(f"  最大回撤: {max_drawdown:.2%}")

                if total_return != -1.0:
                    logger.info(f"  ✅ 策略 {result['strategy_id']} 评估成功")
                    success_count += 1
                else:
                    logger.warning(f"  ⚠️ 策略 {result['strategy_id']} 回报率为-100%")

            logger.info(f"\n🎉 成功评估 {success_count}/{len(evaluation_results)} 个策略")
            return success_count > 0
        else:
            logger.warning("没有成功评估的策略。")
            return False

    except Exception as e:
        logger.error(f"❌ 完整流程测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

if __name__ == "__main__":
    logger.info("开始测试unstack问题修复...")

    test1 = test_market_data_structures()
    test2 = test_unstack_fix()
    test3 = test_autogen_complete_flow()

    if test1 and test2 and test3:
        logger.info("🎉 所有测试通过！unstack问题已修复！")
    else:
        logger.error("❌ 部分测试失败，需要进一步检查")

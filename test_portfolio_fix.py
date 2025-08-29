#!/usr/bin/env python3

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import json
import logging

from datetime import datetime

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_portfolio_fix():
    """测试Portfolio对象方法调用错误修复"""
    logger.info("=== 测试Portfolio对象方法调用错误修复 ===")

    try:
        from autogen.evaluator import StrategyEvaluator
        from autogen.generator import StrategyGenerator
        from backtest.engine.backtest_engine import BacktestEngine
        from core.strategies.base import BaseStrategy

        # 加载搜索空间
        with open('autogen/search_space.json') as f:
            search_space = json.load(f)

        # 初始化组件
        generator = StrategyGenerator(search_space)
        backtest_engine = BacktestEngine()
        evaluator = StrategyEvaluator(backtest_engine)

        logger.info("✅ 所有组件初始化成功")

        # 生成策略
        strategy_id = f"portfolio_fix_test_{datetime.now().strftime('%H%M%S')}"
        strategy_config = generator.generate(strategy_id)
        logger.info(f"✅ 策略生成成功: {strategy_config['name']}")

        # 尝试评估策略
        logger.info("开始策略评估...")
        start_date = '2023-01-01'
        end_date = '2023-01-31'  # 短期测试

        # 创建策略实例
        strategy_instance = BaseStrategy(
            strategy_id=strategy_config['name'],
            symbols=strategy_config['symbols'],
            params=strategy_config.get('params', {})
        )

        performance = evaluator.evaluate(strategy_instance, start_date, end_date)
        logger.info("✅ 策略评估完成!")

        # 分析结果
        logger.info("=== 评估结果 ===")
        for key, value in performance.items():
            if isinstance(value, float):
                if key == 'total_return':
                    logger.info(f"{key}: {value:.2%}")
                elif key in ['sharpe_ratio', 'sortino_ratio', 'calmar_ratio']:
                    logger.info(f"{key}: {value:.3f}")
                elif key in ['max_drawdown']:
                    logger.info(f"{key}: {value:.2%}")
                else:
                    logger.info(f"{key}: {value:.4f}")
            elif key != 'portfolio_values':  # 跳过长列表
                logger.info(f"{key}: {value}")

        # 检查结果
        total_return = performance.get('total_return', -1.0)
        if total_return == -1.0:
            logger.warning("⚠️ 策略回报率为-100%，可能存在其他问题")
            return False
        else:
            logger.info(f"🎉 Portfolio对象方法调用错误已修复！策略回报率: {total_return:.2%}")
            return True

    except Exception as e:
        if "'DataFrame' object has no attribute 'get_daily_portfolio_history'" in str(e):
            logger.error("❌ Portfolio对象方法调用错误仍然存在！")
        else:
            logger.error(f"❌ 测试失败，出现其他错误: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def test_single_strategy_backtest():
    """专门测试单个策略回测流程"""
    logger.info("=== 测试单个策略回测流程 ===")

    try:
        import pandas as pd

        from backtest.engine.backtest_engine import BacktestEngine
        from core.data.structures import MarketData
        from core.strategies.base import BaseStrategy

        # 创建测试数据
        dates = pd.to_datetime(['2023-01-01', '2023-01-02', '2023-01-03'])
        data = {
            ('600519', 'close'): [100, 102, 105],
            ('600519', 'volume'): [1000, 1100, 1200],
            ('000001', 'close'): [50, 51, 52],
            ('000001', 'volume'): [2000, 2100, 2200]
        }
        df = pd.DataFrame(data, index=dates)
        df.columns = pd.MultiIndex.from_tuples(df.columns)
        market_data = MarketData(df)

        # 创建测试策略配置
        strategy_config = {
            'name': 'test_strategy',
            'symbols': ['600519', '000001'],
            'class_name': 'GeneratedStrategy',
            'parameters': {}
        }

        # 初始化回测引擎
        backtest_engine = BacktestEngine()

        # 创建策略实例
        strategy_instance = BaseStrategy(
            strategy_id=strategy_config['name'],
            symbols=strategy_config['symbols'],
            params=strategy_config.get('parameters', {})
        )

        # 调用run_single_strategy_backtest
        logger.info("测试run_single_strategy_backtest...")
        results = backtest_engine.run_single_strategy_backtest(
            strategy=strategy_instance,
            market_data=market_data
        )

        logger.info("✅ run_single_strategy_backtest执行成功!")
        logger.info(f"返回结果类型: {type(results)}")

        # 检查返回结果
        if 'portfolio_history' in results and 'trade_history' in results:
            portfolio_history = results['portfolio_history']
            trade_history = results['trade_history']

            logger.info(f"portfolio_history类型: {type(portfolio_history)}")
            logger.info(f"trade_history类型: {type(trade_history)}")

            if isinstance(portfolio_history, pd.DataFrame):
                logger.info(f"✅ portfolio_history是DataFrame，形状: {portfolio_history.shape}")
            else:
                logger.warning(f"⚠️ portfolio_history不是DataFrame: {type(portfolio_history)}")

            logger.info("🎉 Portfolio对象方法调用错误已修复！")
            return True
        else:
            logger.error("❌ 返回结果格式不正确")
            return False

    except Exception as e:
        if "'DataFrame' object has no attribute 'get_daily_portfolio_history'" in str(e):
            logger.error("❌ Portfolio对象方法调用错误仍然存在！")
        else:
            logger.error(f"❌ 测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

if __name__ == "__main__":
    logger.info("开始测试Portfolio对象方法调用错误修复...")

    test1 = test_single_strategy_backtest()
    test2 = test_portfolio_fix()

    if test1 and test2:
        logger.info("🎉 所有测试通过！Portfolio对象方法调用错误已修复！")
    else:
        logger.error("❌ 部分测试失败")

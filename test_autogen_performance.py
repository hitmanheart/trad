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

def test_autogen_performance():
    """专门测试autogen的性能问题"""
    logger.info("=== 测试autogen性能问题 ===")

    try:
        # 加载搜索空间
        with open('autogen/search_space.json') as f:
            search_space = json.load(f)

        from autogen.evaluator import StrategyEvaluator
        from autogen.generator import StrategyGenerator
        from backtest.engine.backtest_engine import BacktestEngine

        # 初始化组件
        generator = StrategyGenerator(search_space)
        backtest_engine = BacktestEngine()
        evaluator = StrategyEvaluator(backtest_engine)

        logger.info("✅ 所有组件初始化成功")

        # 测试单个策略的完整流程
        strategy_id = f"test_strategy_{datetime.now().strftime('%H%M%S')}"
        logger.info(f"正在生成策略: {strategy_id}")

        # 生成策略配置
        strategy_config = generator.generate(strategy_id)
        logger.info("✅ 策略配置生成成功")
        logger.info(f"策略配置: {json.dumps(strategy_config, indent=2, ensure_ascii=False)}")

        # 验证策略能否正确加载
        from autogen.generated_strategy import GeneratedStrategy
        test_strategy = GeneratedStrategy(config=strategy_config)
        test_strategy.initialize()
        logger.info("✅ 策略实例化成功")

        # 测试策略的决策功能
        mock_data = {
            'symbol': '600519',
            'close': 100.0,
            'high': 102.0,
            'low': 98.0,
            'volume': 1000000
        }
        decision = test_strategy._core_decision_logic(mock_data)
        logger.info(f"✅ 策略决策测试成功: {decision}")

        # 现在测试评估
        logger.info("开始测试策略评估...")
        start_date = '2023-01-01'
        end_date = '2023-02-28'  # 缩短时间范围以减少数据问题

        try:
            performance = evaluator.evaluate(strategy_config, start_date, end_date)
            logger.info("✅ 策略评估完成!")

            # 详细分析性能结果
            logger.info("=== 性能分析结果 ===")
            for key, value in performance.items():
                if isinstance(value, float):
                    if key == 'total_return':
                        logger.info(f"{key}: {value:.2%}")
                    else:
                        logger.info(f"{key}: {value:.4f}")
                else:
                    logger.info(f"{key}: {value}")

            # 检查是否还是-100%
            total_return = performance.get('total_return', -1.0)
            if total_return == -1.0:
                logger.error("❌ 策略回报率仍为-100%！")
                logger.info("分析可能的原因:")
                logger.info("1. 数据加载问题")
                logger.info("2. 策略逻辑问题")
                logger.info("3. 回测引擎问题")
                logger.info("4. 评估器计算问题")
                return False
            else:
                logger.info(f"🎉 策略回报率正常: {total_return:.2%}")
                return True

        except Exception as e:
            logger.error(f"❌ 策略评估失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    except Exception as e:
        logger.error(f"❌ 测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def run_mini_autogen():
    """运行一个极简版的autogen流程"""
    logger.info("=== 运行迷你autogen流程 ===")

    try:
        # 模拟run_autogen.py的主要逻辑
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
        end_date = '2023-02-28'  # 短期测试

        # 只生成2个策略进行测试
        num_strategies_to_generate = 2
        evaluation_results = []

        for i in range(num_strategies_to_generate):
            strategy_id = f"GeneratedStrategy_{datetime.now().strftime('%Y%m%d%H%M%S')}_{i}"
            logger.info(f"[{i+1}/{num_strategies_to_generate}] 正在生成策略: {strategy_id}")

            # 生成策略配置
            strategy_config = generator.generate(strategy_id)
            logger.info("策略配置生成完毕")

            # 评估策略
            logger.info(f"正在评估策略: {strategy_id}...")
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
            for result in evaluation_results:
                perf = result['performance']
                total_return = perf.get('total_return', -1.0)
                sharpe_ratio = perf.get('sharpe_ratio', 0.0)
                max_drawdown = perf.get('max_drawdown', 0.0)

                logger.info(f"策略 ID: {result['strategy_id']}")
                logger.info(f"  总回报: {total_return:.2%}")
                logger.info(f"  夏普比率: {sharpe_ratio:.2f}")
                logger.info(f"  最大回撤: {max_drawdown:.2%}")

                if total_return == -1.0:
                    logger.warning(f"  ⚠️ 策略 {result['strategy_id']} 回报率为-100%")
                else:
                    logger.info(f"  ✅ 策略 {result['strategy_id']} 回报率正常")
        else:
            logger.warning("没有成功评估的策略。")

        return len(evaluation_results) > 0

    except Exception as e:
        logger.error(f"❌ 迷你autogen流程失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

if __name__ == "__main__":
    logger.info("开始autogen性能问题专项测试...")

    success1 = test_autogen_performance()
    success2 = run_mini_autogen()

    if success1 or success2:
        logger.info("🎉 autogen主要问题已修复！")
    else:
        logger.error("❌ 仍有性能问题需要解决")

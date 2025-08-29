#!/usr/bin/env python3

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import logging

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_generated_strategy_import():
    """测试GeneratedStrategy类是否能正确导入"""
    logger.info("=== 测试GeneratedStrategy导入 ===")

    try:
        from autogen.generated_strategy import GeneratedStrategy
        logger.info("✅ GeneratedStrategy 导入成功")

        # 测试基类导入
        from strategies.base_trader import BaseTrader
        logger.info("✅ BaseTrader 基类导入成功")

        # 检查继承关系
        if issubclass(GeneratedStrategy, BaseTrader):
            logger.info("✅ GeneratedStrategy 正确继承自 BaseTrader")
        else:
            logger.error("❌ GeneratedStrategy 未正确继承自 BaseTrader")
            return False

        # 创建实例测试
        test_config = {
            'params': {
                'indicators': [],
                'buy_logic': {'conditions': []},
                'sell_logic': {'conditions': []}
            },
            'symbols': ['600519']
        }

        strategy = GeneratedStrategy(config=test_config)
        logger.info("✅ GeneratedStrategy 实例创建成功")

        # 测试初始化
        strategy.initialize()
        logger.info("✅ GeneratedStrategy 初始化成功")

        # 测试核心决策逻辑
        test_data = {'symbol': '600519', 'close': 100.0}
        decision = strategy._core_decision_logic(test_data)
        logger.info(f"✅ _core_decision_logic 执行成功，决策: {decision}")

        # 验证决策格式
        required_keys = ['action', 'position', 'amount', 'price', 'confidence']
        for key in required_keys:
            if key not in decision:
                logger.error(f"❌ 决策中缺少必需的键: {key}")
                return False

        logger.info("✅ 决策格式验证通过")

        return True

    except ImportError as e:
        logger.error(f"❌ 导入失败: {e}")
        return False
    except Exception as e:
        logger.error(f"❌ 测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def test_strategy_generation():
    """测试策略生成器"""
    logger.info("=== 测试策略生成器 ===")

    try:
        import json

        # 加载搜索空间
        with open('autogen/search_space.json') as f:
            search_space = json.load(f)

        logger.info(f"✅ 搜索空间加载成功: {search_space}")

        from autogen.generator import StrategyGenerator
        generator = StrategyGenerator(search_space)
        logger.info("✅ StrategyGenerator 创建成功")

        # 生成一个测试策略
        strategy_config = generator.generate("test_strategy")
        logger.info(f"✅ 策略生成成功: {strategy_config}")

        return True

    except Exception as e:
        logger.error(f"❌ 策略生成测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

if __name__ == "__main__":
    logger.info("开始测试修复后的autogen组件...")

    success1 = test_generated_strategy_import()
    success2 = test_strategy_generation()

    if success1 and success2:
        logger.info("🎉 所有测试通过！修复成功！")
    else:
        logger.error("❌ 仍有问题需要解决")

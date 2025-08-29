import os
import sys

# 将项目根目录添加到 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..')))

import logging
import unittest

logger = logging.getLogger(__name__)

import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.data.structures import MarketData
from strategies.strategy_manager import StrategyManager
from data.data_loader import DataLoader


class TestBacktestEngine(unittest.TestCase):
    """
    测试 BacktestEngine 的事件驱动回测功能。
    """

    def setUp(self):
        """
        设置测试所需的基本环境。
        """
        # 重置单例，确保测试隔离
        ConfigManager.reset_for_testing()
        DataLoader.reset_instance()

        # 打印 ConfigManager 类的 ID，用于诊断
        logger.info(f"[TEST] ID of ConfigManager class in test: {id(ConfigManager)}")

        # 1. 创建测试用的市场数据
        dates = pd.to_datetime(['2023-01-01', '2023-01-02', '2023-01-03', '2023-01-04', '2023-01-05'])
        data = {
            ('STOCK_A', 'close'): [8, 12, 25, 15, 9],
            ('STOCK_B', 'close'): [15, 8, 9, 22, 25]
        }
        df = pd.DataFrame(data, index=dates)
        df.columns = pd.MultiIndex.from_tuples(df.columns)
        self.market_data = MarketData(df)

        # 2. 配置并初始化 BacktestEngine
        config = {
            'data': {
                'mongodb_uri': 'mongodb://mongo:27017/'
            },
            'initial_capital': 100000,
            'strategy_manager': {
                'champion': {
                    'name': 'MockStrategy',
                    'module': 'strategies.mock_strategy',
                    'class': 'MockStrategy',
                    'symbols': ['STOCK_A', 'STOCK_B'],
                    'params': {
                        'fast_ma': 2,
                        'slow_ma': 4
                    }
                },
                'challenger': {
                    'name': 'MockStrategy',
                    'module': 'strategies.mock_strategy',
                    'class': 'MockStrategy',
                    'symbols': ['STOCK_A', 'STOCK_B'],
                    'params': {
                        'fast_ma': 3,
                        'slow_ma': 5
                    }
                }
            },
            'backtest': {
                'initial_capital': 100000,
                'signal_converter': {
                    'price_field': 'close',
                    'min_trade_value': 100.0
                }
            }
        }

        # 获取一个新的、干净的ConfigManager实例并注入配置
        config_manager = ConfigManager.get_instance()
        logger.info(f"[TEST] ID of created config_manager's class: {id(type(config_manager))}")
        config_manager._config = config # 直接注入测试配置

        self.strategy_manager = StrategyManager(config=config_manager.get_config(), data_cache=None)
        self.engine = BacktestEngine(config_manager=config_manager)

    def test_run_backtest_event_driven(self):
        """
        测试事件驱动的回测循环是否能正确处理信号、生成订单并更新投资组合。
        """
        # 打印初始市场数据
        print("\n[DEBUG] Initial Market Data:")
        print(self.market_data.data)

        # 打印回测引擎配置
        print("\n[DEBUG] Backtest Engine Configuration:")
        print(f"initial_capital: {self.engine.config_manager._config.get('initial_capital')}")

        # 运行回测
        results = self.engine.run_backtest_event_driven(
            strategy_manager=self.strategy_manager,
            market_data=self.market_data
        )

        # 断言结果是字典
        self.assertIsInstance(results, dict)
        self.assertIn('champion', results)
        self.assertIn('challenger', results)

        # 验证每个策略的结果
        for tag, portfolio_history in results.items():
            print(f"\n[DEBUG] Results for {tag}:")
            print(f"Initial Value: {portfolio_history['total_value'].iloc[0]:.2f}")
            print(f"Final Value: {portfolio_history['total_value'].iloc[-1]:.2f}")

            self.assertIsInstance(portfolio_history, pd.DataFrame)
            self.assertFalse(portfolio_history.empty)
            self.assertIn('total_value', portfolio_history.columns)

            final_value = portfolio_history['total_value'].iloc[-1]
            self.assertGreaterEqual(final_value, 100000)  # 确保最终价值大于等于初始资本

if __name__ == '__main__':
    unittest.main()

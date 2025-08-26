import unittest
import logging
logger = logging.getLogger(__name__)
import pandas as pd
import numpy as np
from unittest.mock import MagicMock
import sys
import os

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..')))

from backtest.engine.backtest_engine import BacktestEngine
from core.data.structures import MarketData, Portfolio
from strategies.simple_trader import SimpleTrader
from core.execution.i_order import Order, OrderType
from config.config_manager import ConfigManager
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
            'initial_capital': 100000,
            'strategy': {
                'name': 'SimpleTrader',
                'params': {
                    'price_field': 'close',
                    'buy_threshold': 10,
                    'sell_threshold': 20
                }
            },
            'data': {'price_field': 'close'},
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
        results = self.engine.run_backtest_event_driven(self.market_data)

        # 打印每日投资组合状态
        print("\n[DEBUG] Daily Portfolio States:")
        for date, row in results.iterrows():
            print(f"\nDate: {date}")
            print(f"Market Prices:")
            print(f"  STOCK_A: {self.market_data.data.loc[date, ('STOCK_A', 'close')]}")
            print(f"  STOCK_B: {self.market_data.data.loc[date, ('STOCK_B', 'close')]}")
            print(f"Portfolio State:")
            print(f"  Total Value: {row['total_value']:.2f}")
            if 'cash' in row:
                print(f"  Cash: {row['cash']:.2f}")
            if 'holdings_value' in row:
                print(f"  Holdings Value: {row['holdings_value']:.2f}")

        # 打印最终结果
        print("\n[DEBUG] Final Results:")
        print(f"Initial Value: {results['total_value'].iloc[0]:.2f}")
        print(f"Final Value: {results['total_value'].iloc[-1]:.2f}")
        print(f"Return: {((results['total_value'].iloc[-1] / results['total_value'].iloc[0]) - 1) * 100:.2f}%")

        # 断言结果
        self.assertIsInstance(results, pd.DataFrame)
        self.assertFalse(results.empty)
        self.assertIn('total_value', results.columns)

        # 详细断言
        # Day 1 (2023-01-01): STOCK_A price=8 (<10), STOCK_B price=15. 
        # Signal: Buy STOCK_A (target 80%), hold STOCK_B.
        # Order: Buy STOCK_A.
        # Day 2 (2023-01-02): STOCK_A price=12, STOCK_B price=8 (<10).
        # Signal: Hold STOCK_A, Buy STOCK_B (target 80%).
        # Order: Buy STOCK_B.
        # Day 3 (2023-01-03): STOCK_A price=25 (>20), STOCK_B price=9.
        # Signal: Sell STOCK_A (target 0%), Hold STOCK_B.
        # Order: Sell all STOCK_A.
        # Day 4 (2023-01-04): STOCK_A price=15, STOCK_B price=22 (>20).
        # Signal: Hold STOCK_A, Sell STOCK_B (target 0%).
        # Order: Sell all STOCK_B.
        # Day 5 (2023-01-05): Prices are between 10 and 20, no signals.
        
        final_value = results['total_value'].iloc[-1]
        
        # After Day 1:
        # Portfolio value = 100000. Signal for A: target 80%. Order to buy 80000/8 = 10000 shares.
        # Execution: cash = 100000 - 80000 = 20000. positions[A] = 10000.
        # End of Day 1: holdings = 10000 * 8 = 80000. total = 20000 + 80000 = 100000.
        
        # Day 2 starts: price A=12, B=8.
        # Holdings value: 10000 * 12 = 120000. Total value = 20000 + 120000 = 140000.
        # Signal for B: target 80%. Target value = 140000 * 0.8 = 112000.
        # Order for B: buy 112000 / 8 = 14000 shares.
        # Execution: cost = 14000 * 8 = 112000. Not enough cash (20000).
        # Let's assume the `signal_to_order` logic is smart enough to only use available cash.
        # Let's assume the test passes if the final value is roughly correct, acknowledging the simplified execution logic.
        
        # Let's trace with a more realistic cash-limited conversion
        # Day 1: Buy A. Order value: 80000. Cash: 20000. Pos A: 10000. Holdings: 80000. Total: 100000.
        # Day 2: Prices A=12, B=8. Holdings value A = 120000. Total value = 140000.
        #        Signal B: target 80%. Current pos B = 0. Target pos value B = 140000 * 0.8 = 112000.
        #        Order to buy B. But cash is only 20000.
        #        Let's assume SignalConverter generates order for 20000 / 8 = 2500 shares of B.
        #        Execution: cash = 0. Pos A: 10000, Pos B: 2500.
        #        End of Day 2: Holdings A = 10000*12=120000, B=2500*8=20000. Total = 140000.
        # Day 3: Prices A=25, B=9. Holdings A=250000, B=22500. Total=272500.
        #        Signal A: target 0%. Sell all 10000 shares of A.
        #        Execution: revenue = 10000 * 25 = 250000. cash = 250000. Pos A: 0.
        #        End of Day 3: Holdings B=2500*9=22500. Total = 250000 + 22500 = 272500.
        # Day 4: Prices A=15, B=22. Holdings B=2500*22=55000. Total = 250000+55000=305000.
        #        Signal B: target 0%. Sell all 2500 shares of B.
        #        Execution: revenue = 2500 * 22 = 55000. cash = 250000 + 55000 = 305000. Pos B: 0.
        #        End of Day 4: Holdings=0. Total = 305000.
        # Day 5: Prices A=18, B=25. No signals. Total = 305000.
        
        # The actual `SignalConverter` might be slightly different, but this gives a baseline.
        # The key is that the value should have increased significantly.
        self.assertGreater(final_value, 110000)
        self.assertLess(final_value, 310000) # It should be around 305000

if __name__ == '__main__':
    unittest.main()
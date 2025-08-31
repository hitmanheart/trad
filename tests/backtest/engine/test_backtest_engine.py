import logging
import os
import sys
import unittest

# 将项目根目录添加到 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.data.structures import MarketData
from trad_data.loader.data_loader import DataLoader

logger = logging.getLogger(__name__)

try:
    from strategies.strategy_manager import StrategyManager

    logger.info("[TEST] StrategyManager类导入成功。")
except Exception as e:
    logger.error(f"[TEST] StrategyManager类导入失败: {e}", exc_info=True)
    raise


class TestBacktestEngine(unittest.TestCase):
    """
    测试 BacktestEngine 的事件驱动回测功能。
    """

    def setUp(self):
        """
        设置测试所需的基本环境。
        """
        logger.info("[TEST] setUp方法开始执行。")
        # 重置单例，确保测试隔离
        ConfigManager.reset_for_testing()
        DataLoader.reset_instance()

        # 打印 ConfigManager 类的 ID，用于诊断
        logger.info(f"[TEST] ID of ConfigManager class in test: {id(ConfigManager)}")

        # 1. 创建测试用的市场数据
        dates = pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03", "2023-01-04", "2023-01-05"])
        data = {("STOCK_A", "close"): [8, 12, 25, 15, 9], ("STOCK_B", "close"): [15, 8, 9, 22, 25]}
        df = pd.DataFrame(data, index=dates)
        df.columns = pd.MultiIndex.from_tuples(df.columns)
        self.market_data = MarketData(df)
        logger.info("[TEST] 市场数据创建完成。")

        # 2. 配置并初始化 BacktestEngine
        config = {
            "data": {"mongodb_uri": "mongodb://mongo:27017/"},
            "initial_capital": 100000,
            "strategies": [
                {
                    "name": "champion",
                    "module": "strategies.mock_strategy",
                    "class": "MockStrategy",
                    "symbols": ["STOCK_A", "STOCK_B"],
                    "params": {"fast_ma": 2, "slow_ma": 4},
                    "enabled": True,
                },
                {
                    "name": "challenger",
                    "module": "strategies.mock_strategy",
                    "class": "MockStrategy",
                    "symbols": ["STOCK_A", "STOCK_B"],
                    "params": {"fast_ma": 3, "slow_ma": 5},
                    "enabled": True,
                },
            ],
            "backtest": {
                "initial_capital": 100000,
                "signal_converter": {"price_field": "close", "min_trade_value": 100.0},
            },
        }

        # 获取一个新的、干净的ConfigManager实例并注入配置
        config_manager = ConfigManager.get_instance()
        logger.info(f"[TEST] ID of created config_manager's class: {id(type(config_manager))}")
        config_manager._config = config  # 直接注入测试配置
        logger.info(f"[TEST] 注入的配置: {config}")
        logger.info(f"[TEST] ConfigManager中的配置: {config_manager.get_config()}")

        logger.info("[TEST] 开始模拟StrategyManager。")
        from unittest.mock import MagicMock

        # Mock DataLoader and BacktestDataManager
        self.mock_data_loader = MagicMock(spec=DataLoader)
        self.mock_backtest_data_manager = MagicMock()
        self.mock_backtest_data_manager.get_data.return_value = pd.DataFrame()

        self.strategy_manager = MagicMock(spec=StrategyManager)
        self.champion_strategy = MagicMock()
        self.challenger_strategy = MagicMock()

        self.strategy_manager.get_all_strategies.return_value = {
            "champion": self.champion_strategy,
            "challenger": self.challenger_strategy,
        }
        logger.info("[TEST] StrategyManager模拟完成。")
        self.engine = BacktestEngine(config_manager=config_manager, data_manager=self.mock_backtest_data_manager)
        logger.info("[TEST] setUp方法执行完成。")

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
            strategy_manager=self.strategy_manager, market_data=self.market_data
        )

        # 断言结果是字典
        self.assertIsInstance(results, dict)
        self.assertIn("champion", results)
        self.assertIn("challenger", results)

        # 验证每个策略的结果
        for tag, portfolio in results.items():
            print(f"\n[DEBUG] Results for {tag}:")

            portfolio_history = pd.DataFrame(portfolio.history)

            self.assertIsInstance(portfolio_history, pd.DataFrame)
            # 在某些情况下，历史记录可能为空，因此我们只在它不为空时检查
            if not portfolio_history.empty:
                self.assertIn("total_value", portfolio_history.columns)
                print(f"Initial Value: {portfolio_history['total_value'].iloc[0]:.2f}")
                print(f"Final Value: {portfolio_history['total_value'].iloc[-1]:.2f}")
                final_value = portfolio_history["total_value"].iloc[-1]
                self.assertGreaterEqual(final_value, 100000)  # 确保最终价值大于等于初始资本
            else:
                # 如果历史记录为空，我们至少可以断言最终价值等于初始资本
                self.assertEqual(portfolio.total_value, 100000)


if __name__ == "__main__":
    unittest.main()

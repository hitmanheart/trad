import os
import sys
import unittest

import numpy as np
import pandas as pd
import pytest

# Add project root directory to Python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Check for TensorFlow availability - skip entire module if not available
try:
    import tensorflow
    TENSORFLOW_AVAILABLE = True
except ImportError:
    TENSORFLOW_AVAILABLE = False

# Skip entire module if TensorFlow is not available
pytestmark = pytest.mark.skipif(
    not TENSORFLOW_AVAILABLE,
    reason="TensorFlow not available - skipping reinforcement learning tests"
)

from strategies.trader_explorer import ExplorerTrader, GenericStrategy, StrategyExplorer


class TestExplorerTrader(unittest.TestCase):
    """Explorer trader test class"""

    def setUp(self):
        """Initialize test environment"""
        # 设置随机种子确保测试可重复
        np.random.seed(42)

        self.config = {
            "innovation_threshold": 0.7,
            "exploration_rate": 0.3,
            # 添加 RLAgent 所需的配置项
            "gamma": 0.95,
            "epsilon": 1.0,
            "epsilon_min": 0.01,
            "epsilon_decay": 0.995,
            "learning_rate": 0.001,
            "batch_size": 64,
            "memory_size": 10000,
            # 添加股票池管理器需要的配置项
            "st_threshold": True,
            "loss_threshold": 2,
            "float_cap_threshold": 12,
            "avg_volume_threshold": 5000,
            "price_threshold": 1,
            "delisting_risk": True,
            "update_frequency": 30,
            # 添加其他模块可能需要的配置项
            "stock_pool": {
                "st_threshold": True,
                "loss_threshold": 2,
                "float_cap_threshold": 12,
                "avg_volume_threshold": 5000,
                "price_threshold": 1,
                "delisting_risk": True,
            },
            "stable_stocks_limit": 10,
            "trend_stocks_limit": 10,
            "opportunistic_stocks_limit": 10,
            "explorer_stocks_sample_size": 50,
        }
        self.trader = ExplorerTrader(self.config)

        # Create test data
        dates = pd.date_range(start="2023-01-01", end="2023-01-10", freq="D")
        self.test_data = pd.DataFrame(
            {
                "open": np.random.uniform(100, 200, size=len(dates)),
                "high": np.random.uniform(100, 200, size=len(dates)),
                "low": np.random.uniform(100, 200, size=len(dates)),
                "close": np.random.uniform(100, 200, size=len(dates)),
                "volume": np.random.uniform(100000, 1000000, size=len(dates)),
            },
            index=dates,
        )

    def test_trader_initialization(self):
        """Test trader initialization"""
        self.assertIsNotNone(self.trader)
        self.assertEqual(self.trader.innovation_threshold, 0.7)
        self.assertEqual(self.trader.exploration_rate, 0.3)
        self.assertIsNotNone(self.trader.logger)
        self.assertIsNotNone(self.trader.risk_manager)
        self.assertIsNotNone(self.trader.strategy_explorer)

    def test_make_decision(self):
        """Test decision generation"""
        decision = self.trader.make_decision(self.test_data)
        self.assertIn(decision["action"], ["buy", "sell", "hold"])
        self.assertIsInstance(decision["amount"], int)
        self.assertIsInstance(decision["price"], float)
        self.assertIsInstance(decision["confidence"], float)
        self.assertTrue(0 <= decision["confidence"] <= 1)

    def test_exploration_vs_exploitation(self):
        """Test exploration vs exploitation balance"""
        # Set exploration rate to 0, should always use best strategy
        self.trader.exploration_rate = 0
        self.trader.best_strategy = GenericStrategy("SMA", "trend_following", "1d", "volume")
        decision1 = self.trader.make_decision(self.test_data)
        decision2 = self.trader.make_decision(self.test_data)
        # Since using same strategy and data, decisions should be similar
        self.assertEqual(decision1["action"], decision2["action"])

        # Set exploration rate to 1, should always explore new strategies
        self.trader.exploration_rate = 1
        strategies = []
        for _ in range(5):
            self.trader.make_decision(self.test_data)
            if self.trader.best_strategy:
                strategies.append((self.trader.best_strategy.indicator, self.trader.best_strategy.pattern))
        # Ensure different strategies were generated
        self.assertTrue(len(set(strategies)) > 1)

    def test_strategy_evaluation(self):
        """Test strategy evaluation"""
        strategy = GenericStrategy("RSI", "mean_reversion", "1h", "volatility")
        signals = strategy.apply(self.trader.preprocess_data(self.test_data))
        decision = self.trader.signals_to_decision(signals, self.test_data)
        metrics = self.trader.evaluate_strategy(strategy, self.test_data, decision)

        self.assertIn("profitability", metrics)
        self.assertIn("risk_adjusted_return", metrics)
        self.assertIn("innovation_score", metrics)
        self.assertIn("max_drawdown", metrics)
        self.assertIn("win_rate", metrics)

        self.assertTrue(0 <= metrics["innovation_score"] <= 1)

    def test_position_size_calculation(self):
        """Test position size calculation"""
        # Test buy position
        buy_size = self.trader.calculate_position_size(self.test_data, "buy")
        self.assertIsInstance(buy_size, int)
        self.assertTrue(buy_size >= 1)

        # Test sell position
        sell_size = self.trader.calculate_position_size(self.test_data, "sell")
        self.assertIsInstance(sell_size, int)
        self.assertTrue(sell_size >= 1)


class TestStrategyExplorer(unittest.TestCase):
    """Strategy explorer test class"""

    def setUp(self):
        """Initialize test environment"""
        self.explorer = StrategyExplorer()

    def test_generate_new_strategy(self):
        """Test new strategy generation"""
        strategy = self.explorer.generate_new_strategy()
        self.assertIsInstance(strategy, GenericStrategy)
        self.assertIn(strategy.indicator, self.explorer.strategy_components["indicators"])
        self.assertIn(strategy.pattern, self.explorer.strategy_components["patterns"])
        self.assertIn(strategy.timeframe, self.explorer.strategy_components["timeframes"])
        self.assertIn(strategy.filter, self.explorer.strategy_components["filters"])

    def test_add_known_strategy(self):
        """Test adding known strategy"""
        initial_count = len(self.explorer.known_strategies)
        strategy = GenericStrategy("MACD", "momentum", "5min", "liquidity")
        self.explorer.add_known_strategy(strategy)
        self.assertEqual(len(self.explorer.known_strategies), initial_count + 1)


if __name__ == "__main__":
    unittest.main()

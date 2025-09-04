import unittest

from unittest.mock import MagicMock

from strategies.strategy_manager import StrategyManager


class TestStrategyManager(unittest.TestCase):
    def test_strategy_manager_initialization(self):
        """测试策略管理器初始化"""
        config = {"strategies": []}
        data_cache = MagicMock()

        strategy_manager = StrategyManager(config, data_cache)

        self.assertIsInstance(strategy_manager, StrategyManager)
        self.assertEqual(strategy_manager.strategies, {})

    def test_list_strategies(self):
        """测试列出策略"""
        config = {"strategies": []}
        data_cache = MagicMock()

        strategy_manager = StrategyManager(config, data_cache)

        # 添加一个模拟策略
        mock_strategy = MagicMock()
        strategy_manager.strategies["test_strategy"] = mock_strategy

        strategies = strategy_manager.list_strategies()
        self.assertIn("test_strategy", strategies)
        self.assertEqual(len(strategies), 1)


if __name__ == "__main__":
    unittest.main()

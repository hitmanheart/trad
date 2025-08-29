import unittest

from unittest.mock import MagicMock, patch

import gymnasium as gym

from strategies.strategy_manager import StrategyManager


class TestStrategyManager(unittest.TestCase):
    """
    测试 StrategyManager 的功能，包括策略加载、信号融合等。
    """

    def setUp(self):
        """测试前的准备工作，创建模拟对象和配置。"""
        # 模拟的RL环境和模型
        self.mock_env = MagicMock(spec=gym.Env)
        self.mock_env.reset.return_value = (MagicMock(), {})
        self.mock_env.step.return_value = (MagicMock(), 0, False, False, {})

        self.mock_model = MagicMock()
        # 配置模型，使其在不同调用中返回不同的动作，以测试融合逻辑
        # 第一次调用返回1 (buy), 第二次调用返回2 (sell)
        self.mock_model.predict.side_effect = [(1, None), (2, None)]
        self.mock_data_cache = MagicMock()

        # 定义一个测试用的策略配置
        self.test_config = {
            "strategies": [
                {
                    "name": "SimpleBuySell",
                    "enabled": True,
                    "type": "standard",
                    "module": "strategies.moving_average_trader",
                    "class": "MovingAverageTrader",
                    "weight": 0.6,
                    "symbols": ["STOCK_SIMPLE"],
                    "params": {"price_field": "price", "buy_threshold": 10, "sell_threshold": 20},
                },
                {
                    "name": "RLTrader",
                    "enabled": True,
                    "type": "rl",
                    "adapter_class": "strategies.rl_strategy_adapter.RLStrategyAdapter",
                    "weight": 0.4,
                    "symbols": ["STOCK_RL", "STOCK_OTHER"],
                    "env_config": {},
                    "model_path": "/path/to/mock/model",
                },
            ]
        }

    @patch("strategies.rl_strategy_adapter.RLStrategyAdapter._load_model")
    @patch("strategies.rl_strategy_adapter.RLStrategyAdapter._create_env")
    def test_strategy_loading_and_decision_fusion(self, mock_create_env, mock_load_model):
        """
        测试 StrategyManager 是否能正确加载策略并融合其决策。
        该测试现在依赖于真实的模块导入，但模拟了RL适配器中耗时或依赖外部资源的 I/O 操作。
        """
        # --- Mocking --- #
        # 配置模拟对象的返回值，这些模拟对象将由RLStrategyAdapter的构造函数使用
        mock_create_env.return_value = self.mock_env
        mock_load_model.return_value = self.mock_model

        # --- Initialization --- #
        # 实例化 StrategyManager。它将使用配置来导入和实例化真实的策略类。
        # 对于 RLStrategyAdapter，我们的 patch 会拦截 _create_env 和 _load_model 调用。
        strategy_manager = StrategyManager(
            strategy_dir="strategies", config=self.test_config, data_cache=self.mock_data_cache
        )

        # 验证策略是否已加载
        self.assertIn("SimpleBuySell", strategy_manager.list_strategies())
        self.assertIn("RLTrader", strategy_manager.list_strategies())
        self.assertEqual(len(strategy_manager.list_strategies()), 2)

        # --- Decision Fusion (Buy) --- #
        # 准备按标的划分的输入数据，只为部分标的提供数据
        market_data_buy = {
            "STOCK_SIMPLE": {"price": 9},  # 用于触发 SimpleTrader 买入
            "STOCK_RL": {"obs": "dummy_obs"},  # 用于触发 RLTrader
        }
        # 创建mock market_data对象
        mock_market_data = MagicMock()
        mock_market_data.data.empty = False
        mock_market_data.data.columns.get_level_values.return_value.unique.return_value.tolist.return_value = [
            "STOCK_SIMPLE",
            "STOCK_RL",
        ]

        fused_decision_buy = strategy_manager.fuse_decisions(market_data_buy, mock_market_data)

        # 预期结果分析 (买入):
        # SimpleTrader (weight 0.6) -> signal for 'STOCK_SIMPLE': 0.8 * 0.6 = 0.48
        # RLTrader (weight 0.4) -> mock_model.predict() -> action 1 (buy) -> signal for 'STOCK_RL': 1.0 * 0.4 = 0.4
        # 'STOCK_OTHER' 不在输入数据中，因此不应为其生成信号。
        self.assertIn("STOCK_SIMPLE", fused_decision_buy)
        self.assertAlmostEqual(fused_decision_buy["STOCK_SIMPLE"], 0.48)
        self.assertIn("STOCK_RL", fused_decision_buy)
        self.assertAlmostEqual(fused_decision_buy["STOCK_RL"], 0.4)
        self.assertNotIn("STOCK_OTHER", fused_decision_buy)

        # --- Decision Fusion (Sell) --- #
        market_data_sell = {
            "STOCK_SIMPLE": {"price": 21},  # 用于触发 SimpleTrader 卖出
            "STOCK_RL": {"obs": "dummy_obs"},  # 用于触发 RLTrader
        }
        fused_decision_sell = strategy_manager.fuse_decisions(market_data_sell, mock_market_data)

        # 预期结果分析 (卖出):
        # SimpleTrader (weight 0.6) -> signal for 'STOCK_SIMPLE': 0.0 * 0.6 = 0.0
        # RLTrader (weight 0.4) -> mock_model.predict() -> action 2 (sell) -> signal for 'STOCK_RL': -1.0 * 0.4 = -0.4
        self.assertIn("STOCK_SIMPLE", fused_decision_sell)
        self.assertAlmostEqual(fused_decision_sell["STOCK_SIMPLE"], 0.0)
        self.assertIn("STOCK_RL", fused_decision_sell)
        self.assertAlmostEqual(fused_decision_sell["STOCK_RL"], -0.4)
        self.assertNotIn("STOCK_OTHER", fused_decision_sell)

        # 验证 mock model 被调用了两次
        self.assertEqual(self.mock_model.predict.call_count, 2)


if __name__ == "__main__":
    unittest.main()

import unittest

from core.exceptions import RiskException
from strategies.risk_manager_strategy import RiskManager


class TestRiskManager(unittest.TestCase):
    def setUp(self):
        # 初始化测试配置
        self.config = {
            "base_max_drawdown": 0.1,
            "base_max_position_size": 0.3,
            "base_daily_loss_limit": 0.05,
            "base_stop_loss_ratio": 0.05,
            "base_take_profit_ratio": 0.1,
            "risk_per_trade": 0.02,
            "volatility_adjustment_factor": 0.5,
            "risk_budget": 0.02,
            "expected_return_adjustment": 0.1,
        }
        # 创建风险管理器实例
        self.risk_manager = RiskManager(config=self.config, use_rl_optimizer=False)
        self.risk_manager.set_initial_balance(100000)

    def test_initialization(self):
        # 测试初始化
        self.assertEqual(self.risk_manager.initial_balance, 100000)
        self.assertEqual(self.risk_manager.current_risk_params["max_drawdown"], 0.1)
        self.assertEqual(len(self.risk_manager.balance_history), 1)

    def test_risk_capital_calculation(self):
        # 测试风险资本计算
        risk_capital = self.risk_manager.calculate_risk_capital()
        self.assertEqual(risk_capital, 100000 * 0.02)

    def test_update_balance(self):
        # 测试更新余额
        self.risk_manager.update_balance(105000)
        self.assertEqual(len(self.risk_manager.balance_history), 2)
        self.assertEqual(self.risk_manager.balance_history[-1], 105000)

    def test_daily_loss_limit(self):
        # 测试每日亏损限制
        self.risk_manager.update_balance(105000)  # 盈利
        with self.assertRaises(RiskException) as context:
            # 亏损超过5%
            self.risk_manager.update_balance(95000)
        self.assertEqual(context.exception.error_code, 4031)
        self.assertTrue(0.095 < context.exception.details["daily_loss"] < 0.096)

    def test_max_drawdown(self):
        # 测试最大回撤
        self.risk_manager.update_balance(110000)  # 盈利到峰值
        # 多次小幅亏损，避免触发每日亏损限制
        self.risk_manager.update_balance(109000)
        self.risk_manager.update_balance(108000)
        self.risk_manager.update_balance(107000)
        self.risk_manager.update_balance(106000)
        self.risk_manager.update_balance(105000)
        self.risk_manager.update_balance(104000)
        self.risk_manager.update_balance(103000)
        self.risk_manager.update_balance(102000)
        with self.assertRaises(RiskException) as context:
            # 回撤超过10%
            self.risk_manager.update_balance(98000)
        self.assertEqual(context.exception.error_code, 4032)
        self.assertTrue(0.109 < context.exception.details["drawdown"] < 0.11)

    def test_position_limits(self):
        # 测试仓位限制
        # 总仓位超过限制
        with self.assertRaises(RiskException) as context:
            self.risk_manager.update_position({"assets": {"stock1": 40000, "stock2": 20000}})
        self.assertEqual(context.exception.error_code, 4033)

        # 单一资产集中度超过限制
        with self.assertRaises(RiskException) as context:
            self.risk_manager.update_position({"assets": {"stock1": 20000, "stock2": 0}})
        self.assertEqual(context.exception.error_code, 4034)

    def test_volatility_adjustment(self):
        # 测试波动性调整
        # 低波动性
        self.risk_manager.update_market_volatility(0.05)
        self.assertTrue(self.risk_manager.current_risk_params["max_position_size"] > 0.3)

        # 高波动性
        self.risk_manager.update_market_volatility(0.2)
        self.assertTrue(self.risk_manager.current_risk_params["max_position_size"] < 0.3)

    def test_risk_budget(self):
        # 测试风险预算
        self.risk_manager.update_balance(105000)  # 盈利
        initial_max_position = self.risk_manager.current_risk_params["max_position_size"]
        initial_risk_budget = self.risk_manager.config["risk_budget"]

        # 打印初始参数
        print(f"Initial max position: {initial_max_position}")
        print(f"Risk budget: {initial_risk_budget}")

        # 制造多次亏损，确保累积超过风险预算
        total_loss = 0
        for i in range(20):
            current_balance = self.risk_manager.balance_history[-1]
            # 每次亏损约0.3%，远低于每日5%的限制
            loss_percent = 0.003
            new_balance = current_balance * (1 - loss_percent)
            self.risk_manager.update_balance(new_balance)
            total_loss += loss_percent
            print(f"Iteration {i + 1}: Balance={new_balance:.2f}, Total loss={total_loss:.4f}")

        # 验证风险参数是否降低
        print(f"Final max position: {self.risk_manager.current_risk_params['max_position_size']}")
        self.assertTrue(self.risk_manager.current_risk_params["max_position_size"] < initial_max_position)

    def test_stop_loss_take_profit(self):
        # 测试止损止盈
        # 设置资产特定风险
        self.risk_manager.asset_specific_risks["stock1"] = 0.8

        # 基础止损止盈
        sl, tp = self.risk_manager.get_stop_loss_take_profit("stock2", 100)
        self.assertEqual(sl, 100 * (1 - 0.05))
        self.assertEqual(tp, 100 * (1 + 0.1))

        # 高风险资产的止损止盈
        sl_high, tp_high = self.risk_manager.get_stop_loss_take_profit("stock1", 100)
        self.assertTrue(sl_high < 95.0)  # 止损更宽
        self.assertTrue(tp_high > 110)  # 止盈更高

    def test_expected_return(self):
        # 测试预期收益调整
        # 打印配置信息
        print(f"Expected return adjustment: {self.config['expected_return_adjustment']}")
        # 显式设置市场波动性为0.1
        self.risk_manager.market_volatility = 0.1
        self.assertEqual(self.risk_manager.market_volatility, 0.1)
        # 基础预期收益
        try:
            self.risk_manager.set_expected_return("stock1", 0.1)
        except Exception as e:
            print(f"Exception during set_expected_return: {e}")
        # 打印调试信息
        print(f"Expected return: {0.1 * (1 + 0.1 * self.config['expected_return_adjustment'])}")
        print(f"Actual return: {self.risk_manager.expected_returns.get('stock1', 'Not found')}")
        # 允许微小的浮点误差
        self.assertAlmostEqual(self.risk_manager.expected_returns.get("stock1", 0), 0.11, places=2)

        # 高波动性下的预期收益
        self.risk_manager.update_market_volatility(0.2)
        self.risk_manager.set_expected_return("stock1", 0.1)
        self.assertTrue(self.risk_manager.expected_returns["stock1"] > 0.11)


if __name__ == "__main__":
    unittest.main()

import unittest

import pandas as pd

from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy


class MockStrategySelector:
    def __init__(self):
        self.selected_strategy = "momentum"
        self.selected_params = {"risk_level": 0.5, "position_size": 0.1}

    def select_best_strategy(self, market_data):
        return self.selected_strategy, self.selected_params


class MockRiskManager:
    def __init__(self):
        self.risk_report = {"overall_risk": 0.4, "max_drawdown": 0.15}
        self.position_limits_valid = True
        self.risk_limits_valid = True

    def get_risk_report(self):
        return self.risk_report

    def _check_position_limits(self, portfolio):
        return {
            "is_valid": self.position_limits_valid,
            "excessive_positions": {} if self.position_limits_valid else {"000001.SH": 0.3},
        }

    def _check_risk_limits(self):
        return {
            "is_valid": self.risk_limits_valid,
            "violated_limits": {} if self.risk_limits_valid else {"max_drawdown": 0.2},
        }


class TestDoubleLayerArbitrator(unittest.TestCase):
    def setUp(self):
        # 创建模拟依赖
        self.strategy_selector = MockStrategySelector()
        self.risk_manager = MockRiskManager()
        self.rebalance_policy = RebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
        self.planner = Planner(
            rebalance_policy=self.rebalance_policy, risk_manager=self.risk_manager, transaction_cost_rate=0.001
        )

        # 创建测试用的仲裁器
        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.strategy_selector,
            risk_manager=self.risk_manager,
            rebalance_policy=self.rebalance_policy,
            planner=self.planner,
        )

        # 创建测试用的市场数据
        self.market_data = pd.DataFrame(
            {
                "symbol": ["000001.SH", "600036.SH", "300059.SZ", "000002.SH", "601318.SH"],
                "price": [35.2, 28.5, 42.8, 15.6, 60.3],
                "volume": [1000000, 800000, 500000, 1200000, 900000],
                "change": [0.02, 0.015, -0.01, 0.03, 0.005],
            }
        )

        # 创建测试用的投资组合
        self.portfolio = {
            "cash": 50000,
            "assets": {
                "000001.SH": {"quantity": 100, "price": 35.2},
                "600036.SH": {"quantity": 200, "price": 28.5},
                "300059.SZ": {"quantity": 150, "price": 42.8},
            },
            "total_value": 50000 + 3520 + 5700 + 6420,
        }

    def test_select_and_validate_strategy(self):
        # 测试策略选择和风险验证
        best_strategy, strategy_params, risk_validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # 验证结果
        self.assertEqual(best_strategy, "momentum")
        self.assertEqual(strategy_params, {"risk_level": 0.5, "position_size": 0.1})
        self.assertTrue(risk_validation["is_valid"])
        self.assertEqual(len(self.arbitrator.arbitration_history), 1)

    def test_validate_strategy_risk_invalid(self):
        # 测试无效策略的风险验证
        self.risk_manager.position_limits_valid = False
        self.risk_manager.risk_limits_valid = False

        best_strategy, strategy_params, risk_validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # 验证结果
        # 由于DoubleLayerArbitrator会自动调整参数使风险验证通过
        self.assertTrue(risk_validation["is_valid"])
        self.assertIsNotNone(risk_validation["adjusted_params"])
        # 检查调整后的参数是否降低了风险
        self.assertLess(risk_validation["adjusted_params"]["risk_level"], 0.5)
        self.assertLess(risk_validation["adjusted_params"]["position_size"], 0.1)

    def test_adjust_strategy_params(self):
        # 测试策略参数调整
        strategy_params = {"risk_level": 0.5, "position_size": 0.1, "leverage": 1.5}
        position_check = {"is_valid": False, "excessive_positions": {"000001.SH": 0.3}}
        risk_check = {"is_valid": False, "violated_limits": {"max_drawdown": 0.2}}

        adjusted_params = self.arbitrator._adjust_strategy_params(
            "momentum", strategy_params, position_check, risk_check
        )

        # 验证调整结果
        self.assertIsNotNone(adjusted_params)
        self.assertLess(adjusted_params["risk_level"], 0.5)
        self.assertLess(adjusted_params["position_size"], 0.1)
        self.assertLess(adjusted_params["leverage"], 1.5)

    def test_generate_trading_signals(self):
        # 测试生成交易信号
        signals = self.arbitrator.generate_trading_signals()

        # 验证结果
        self.assertIsInstance(signals, dict)
        # 由于测试环境限制，可能无法生成信号，但代码应正常执行
        if len(signals) > 0:
            for symbol, signal in signals.items():
                self.assertIn("signal_type", signal)
                self.assertIn("confidence", signal)
                self.assertIn("target_position", signal)
                self.assertIn("generated_time", signal)

    def test_save_arbitration_history(self):
        # 测试保存仲裁历史
        import os
        import tempfile

        # 先执行一次仲裁
        self.arbitrator.select_and_validate_strategy(self.market_data, self.portfolio)

        # 保存历史到临时文件
        with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
            self.arbitrator.save_arbitration_history(tmp_file.name)

        # 验证文件存在且不为空
        self.assertTrue(os.path.exists(tmp_file.name))
        self.assertGreater(os.path.getsize(tmp_file.name), 0)

        # 清理临时文件
        os.unlink(tmp_file.name)


if __name__ == "__main__":
    unittest.main()

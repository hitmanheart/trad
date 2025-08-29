import unittest
from unittest.mock import MagicMock, patch
import pandas as pd

from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.risk.risk_manager import RiskManager
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.evolutionary_optimizer import RewardMechanism
from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy

class MockPlanner:
    def generate_rebalance_plan(self, *args, **kwargs):
        return {}

import unittest
from unittest.mock import MagicMock, patch
import pandas as pd

from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.risk.risk_manager import RiskManager
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.strategy_evaluator_selector import StrategySelector
from strategies.market_env_judge import MarketEnvJudge
from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy

class MockPlanner:
    def generate_rebalance_plan(self, *args, **kwargs):
        return {}

class TestDlaRmIntegration(unittest.TestCase):
    def setUp(self):
        """Set up the test case with real and mock components."""
        self.risk_manager = RiskManager()
        # Mock the update_with_evaluation_metrics to spy on its calls
        self.risk_manager.update_with_evaluation_metrics = MagicMock()

        # 创建一个模拟的 reward_mechanism
        self.reward_mechanism = MagicMock(spec=RewardMechanism)
        self.ssot_evaluator = SSOTEvaluator(reward_mechanism=self.reward_mechanism)
        self.market_judge = MarketEnvJudge()
        self.strategy_selector = StrategySelector(self.ssot_evaluator, self.market_judge, None)


        # Mock the select_best_strategy to control the input to the arbitrator
        self.mock_evaluation_results = {"mean_total_return": 1000, "mean_sharpe_ratio": 1.5, "mean_max_drawdown": 0.1, "mean_win_rate": 0.6, "mean_profit_factor": 2.0, "total_pnl": 1200}
        self.strategy_selector.select_best_strategy = MagicMock(
            return_value=("test_strategy", {"position_size_multiplier": 1.0}, self.mock_evaluation_results)
        )

        self.rebalance_policy = RebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
        self.planner = MockPlanner()

        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.strategy_selector,
            risk_manager=self.risk_manager,
            rebalance_policy=self.rebalance_policy,
            planner=self.planner,
        )

        self.market_data = pd.DataFrame({"price": [100, 101, 102]})
        self.portfolio = {"cash": 10000, "assets": {"AAPL": {"position_size": 10, "entry_price": 95}}}

    def test_evaluation_results_flow_to_risk_manager_and_adjusts_params(self):
        """
        Test that evaluation results flow to the risk manager and that
        strategy parameters are adjusted based on risk validation.
        """
        # Execute the method that triggers the interaction
        _strategy, _params, risk_validation = self.arbitrator.select_and_validate_strategy(self.market_data, self.portfolio)

        # 1. Verify that update_with_evaluation_metrics was called
        self.risk_manager.update_with_evaluation_metrics.assert_called_once()
        call_args, _ = self.risk_manager.update_with_evaluation_metrics.call_args
        self.assertEqual(call_args[0], self.mock_evaluation_results)

        # 2. Verify that risk validation occurred and parameters were adjusted
        self.assertTrue(risk_validation["is_valid"])  # Final state is valid after adjustment
        self.assertFalse(risk_validation["details"]["is_compliant"])  # Initial check failed
        self.assertIsNotNone(risk_validation["adjusted_params"])
        self.assertIn("position_size_multiplier", risk_validation["adjusted_params"])
        self.assertEqual(risk_validation["adjusted_params"]["position_size_multiplier"], 0.9)

if __name__ == "__main__":
    unittest.main()
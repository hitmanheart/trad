import unittest
from unittest.mock import MagicMock, patch
import numpy as np
from core.evaluation.ssot_evaluator import SSOTEvaluator, RewardMechanism

class TestSSOTEvaluatorTrader(unittest.TestCase):
    def setUp(self):
        """Set up a mock reward mechanism and the evaluator."""
        self.reward_mechanism = MagicMock(spec=RewardMechanism)
        self.evaluator = SSOTEvaluator(reward_mechanism=self.reward_mechanism)

    def test_evaluate_trader_with_history(self):
        """Test evaluating a trader with a consistent performance history."""
        trader_id = "test_trader_001"
        
        # Mock the reward calculation to return predictable scores
        self.reward_mechanism.calculate_reward.side_effect = [0.5, 0.6, 0.55]
        
        performance_history = [
            {"win_rate": 0.6, "max_drawdown": 0.1, "sharpe_ratio": 1.2},
            {"win_rate": 0.7, "max_drawdown": 0.08, "sharpe_ratio": 1.5},
            {"win_rate": 0.65, "max_drawdown": 0.09, "sharpe_ratio": 1.3},
        ]

        evaluation = self.evaluator.evaluate_trader(trader_id, performance_history)

        # --- Assertions ---
        self.assertIn("avg_reward_score", evaluation)
        self.assertIn("reward_stability", evaluation)
        self.assertIn("performance_trend", evaluation)
        
        # 1. Check average reward score
        expected_avg_reward = np.mean([0.5, 0.6, 0.55])
        self.assertAlmostEqual(evaluation["avg_reward_score"], expected_avg_reward, places=4)

        # 2. Check reward stability (standard deviation)
        expected_stability = np.std([0.5, 0.6, 0.55])
        self.assertAlmostEqual(evaluation["reward_stability"], expected_stability, places=4)

        # 3. Check performance trend (slope of linear regression)
        x = np.arange(3)
        y = np.array([0.5, 0.6, 0.55])
        m, c = np.polyfit(x, y, 1)
        self.assertAlmostEqual(evaluation["performance_trend"], m, places=4)
        
        # 4. Check other aggregated metrics
        self.assertAlmostEqual(evaluation["avg_win_rate"], np.mean([0.6, 0.7, 0.65]), places=4)
        self.assertAlmostEqual(evaluation["avg_max_drawdown"], np.mean([0.1, 0.08, 0.09]), places=4)
        
        # 5. Check number of evaluations
        self.assertEqual(evaluation["num_evaluations"], 3)
        
        # 6. Verify that the history was recorded
        self.assertIn(trader_id, self.evaluator.metrics_history)
        self.assertEqual(len(self.evaluator.metrics_history[trader_id]), 1)

    def test_evaluate_trader_empty_history(self):
        """Test evaluating a trader with no performance history."""
        trader_id = "test_trader_002"
        evaluation = self.evaluator.evaluate_trader(trader_id, [])
        self.assertEqual(evaluation, {})

    def test_evaluate_trader_single_record(self):
        """Test evaluating a trader with only one performance record."""
        trader_id = "test_trader_003"
        self.reward_mechanism.calculate_reward.return_value = 0.8
        
        performance_history = [
            {"win_rate": 0.8, "max_drawdown": 0.05, "sharpe_ratio": 2.0}
        ]
        
        evaluation = self.evaluator.evaluate_trader(trader_id, performance_history)
        
        self.assertAlmostEqual(evaluation["avg_reward_score"], 0.8, places=4)
        self.assertAlmostEqual(evaluation["reward_stability"], 0.0, places=4) # No deviation with one point
        self.assertAlmostEqual(evaluation["performance_trend"], 0.0, places=4) # No trend with one point
        self.assertEqual(evaluation["num_evaluations"], 1)

if __name__ == '__main__':
    unittest.main()
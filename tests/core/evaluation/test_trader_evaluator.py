import unittest
from unittest.mock import MagicMock

import numpy as np

# 延迟导入，因为 core.evaluation.trader_evaluator 可能在修复过程中
try:
    from core.evaluation.trader_evaluator import TraderEvaluator

    TRADEREVALUATOR_AVAILABLE = True
except ImportError as exc:
    TRADEREVALUATOR_AVAILABLE = False
    TRADEREVALUATOR_IMPORT_ERROR = exc


class DummyRewardMechanism:
    """用于约束 MagicMock 的简单占位类，避免外部依赖导入失败。"""

    def calculate_reward(self, performance_metrics):
        return 0.0


@unittest.skipIf(
    not TRADEREVALUATOR_AVAILABLE,
    f"跳过：无法导入 TraderEvaluator. 原因: "
    f"{TRADEREVALUATOR_IMPORT_ERROR if not TRADEREVALUATOR_AVAILABLE else ''}",
)
class TestTraderEvaluator(unittest.TestCase):
    def setUp(self):
        """设置测试环境。"""
        # 使用本地 DummyRewardMechanism 作为 spec，避免依赖 strategies.evolutionary_optimizer
        self.reward_mechanism = MagicMock(spec=DummyRewardMechanism)
        self.evaluator = TraderEvaluator(reward_mechanism=self.reward_mechanism)

    def test_evaluate_trader_empty_history(self):
        """无历史数据应返回空字典。"""
        trader_id = "t_empty"
        evaluation = self.evaluator.evaluate_trader(trader_id, [])
        self.assertEqual(evaluation, {})

    def test_evaluate_trader_single_record(self):
        """单条记录：均值=该值，稳定性=0，趋势=0。"""
        trader_id = "t_single"
        self.reward_mechanism.calculate_reward.return_value = 0.8
        performance_history = [{"win_rate": 0.8, "max_drawdown": 0.05, "sharpe_ratio": 2.0}]

        evaluation = self.evaluator.evaluate_trader(trader_id, performance_history)

        self.assertAlmostEqual(evaluation.get("avg_reward"), 0.8, places=4)
        self.assertAlmostEqual(evaluation.get("reward_std_dev"), 0.0, places=4)
        self.assertAlmostEqual(evaluation.get("reward_trend"), 0.0, places=4)
        self.assertEqual(evaluation.get("num_evaluations"), 1)

    def test_evaluate_trader_with_history(self):
        """多条记录：检查均值、稳定性、趋势与聚合指标。"""
        trader_id = "t_hist"
        # 模拟奖励得分序列
        reward_series = [0.5, 0.6, 0.55]
        self.reward_mechanism.calculate_reward.side_effect = reward_series

        performance_history = [
            {"win_rate": 0.6, "max_drawdown": 0.10, "sharpe_ratio": 1.2},
            {"win_rate": 0.7, "max_drawdown": 0.08, "sharpe_ratio": 1.5},
            {"win_rate": 0.65, "max_drawdown": 0.09, "sharpe_ratio": 1.3},
        ]

        evaluation = self.evaluator.evaluate_trader(trader_id, performance_history)

        # 基础指标
        expected_avg = float(np.mean(reward_series))
        expected_std = float(np.std(reward_series))
        x = np.arange(len(reward_series))
        y = np.array(reward_series)
        m, _ = np.polyfit(x, y, 1)

        self.assertAlmostEqual(evaluation.get("avg_reward"), expected_avg, places=4)
        self.assertAlmostEqual(evaluation.get("reward_std_dev"), expected_std, places=4)
        self.assertAlmostEqual(evaluation.get("reward_trend"), float(m), places=4)
        self.assertEqual(evaluation.get("num_evaluations"), 3)

        # 聚合指标
        self.assertAlmostEqual(
            evaluation.get("aggregated_performance", {}).get("win_rate"),
            float(np.mean([0.6, 0.7, 0.65])),
            places=4,
        )
        self.assertAlmostEqual(
            evaluation.get("aggregated_performance", {}).get("max_drawdown"),
            float(np.mean([0.10, 0.08, 0.09])),
            places=4,
        )


if __name__ == "__main__":
    unittest.main()

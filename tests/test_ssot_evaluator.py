import os
import unittest

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from core.evaluation import RewardMechanism, SSOTEvaluator


class TestSSOTEvaluator(unittest.TestCase):
    """SSOT评估器测试类"""

    def setUp(self):
        """初始化测试环境"""
        # 创建奖励机制
        self.reward_mechanism = RewardMechanism()

        # 创建评估器
        self.evaluator = SSOTEvaluator(self.reward_mechanism)

        # 创建模拟回测结果
        self.backtest_results = {
            "total_return": 0.25,
            "sharpe_ratio": 1.5,
            "max_drawdown": 0.1,
            "win_rate": 0.6,
            "turnover": 0.8,
            "cvar": 0.05,
            "hit_rate": 0.55,
            "portfolio_value": 12500,
            "initial_balance": 10000,
            "returns": [0.01, 0.02, -0.01, 0.03, 0.02, -0.005, 0.015],
            "wins": 4,
            "total_trades": 7,
            "total_profit": 1500,
            "total_loss": 500,
        }

        # 创建模拟数据
        dates = [datetime.now() - timedelta(days=i) for i in range(100)]
        dates.reverse()
        self.test_data = pd.DataFrame(
            {
                "date": dates,
                "close": np.cumsum(np.random.randn(100)) + 100,
                "volume": np.random.randint(1000, 10000, 100),
            }
        )

    def test_evaluate_strategy(self):
        """测试评估策略功能"""
        # 评估策略
        evaluation = self.evaluator.evaluate_strategy("test_strategy", self.backtest_results)

        # 验证结果
        self.assertIsInstance(evaluation, dict)
        self.assertIn("total_return", evaluation)
        self.assertIn("sharpe_ratio", evaluation)
        self.assertIn("max_drawdown", evaluation)
        self.assertIn("win_rate", evaluation)
        self.assertIn("reward_score", evaluation)

        # 验证具体值
        self.assertEqual(evaluation["total_return"], 0.25)
        self.assertEqual(evaluation["sharpe_ratio"], 1.5)
        self.assertEqual(evaluation["max_drawdown"], 0.1)
        self.assertEqual(evaluation["win_rate"], 0.6)

        # 验证奖励得分是否在合理范围内
        self.assertTrue(-1 <= evaluation["reward_score"] <= 1)

    def test_reward_mechanism(self):
        """测试奖励机制功能"""
        # 计算奖励得分
        reward_score = self.reward_mechanism.calculate_reward(**self.backtest_results)

        # 验证奖励得分是否在合理范围内
        self.assertTrue(-1 <= reward_score <= 1)

        # 修改权重
        self.reward_mechanism.set_weights({"sharpe_ratio": 0.5})

        # 重新计算奖励得分
        new_reward_score = self.reward_mechanism.calculate_reward(**self.backtest_results)

        # 验证权重修改是否生效
        self.assertNotEqual(reward_score, new_reward_score)

        # 重置权重
        self.reward_mechanism.reset_weights()

        # 重新计算奖励得分
        reset_reward_score = self.reward_mechanism.calculate_reward(**self.backtest_results)

        # 验证权重重置是否生效
        self.assertEqual(reward_score, reset_reward_score)

    def test_get_strategy_ranking(self):
        """测试获取策略排名功能"""
        # 评估多个策略
        for i in range(3):
            strategy_name = f"strategy_{i}"
            # 生成略有不同的回测结果
            results = self.backtest_results.copy()
            results["total_return"] = 0.2 + i * 0.05
            results["sharpe_ratio"] = 1.2 + i * 0.2
            self.evaluator.evaluate_strategy(strategy_name, results)

        # 获取排名
        ranking = self.evaluator.get_strategy_ranking()

        # 验证排名
        self.assertEqual(len(ranking), 3)
        self.assertEqual(ranking[0][0], "strategy_2")  # 预期total_return最高的策略排名第一
        self.assertEqual(ranking[1][0], "strategy_1")
        self.assertEqual(ranking[2][0], "strategy_0")

    def test_purged_walk_forward(self):
        """测试Purged Walk-Forward交叉验证功能"""

        # 定义简单的策略函数
        def simple_strategy(train_data, test_data):
            # 简单策略：如果价格上涨则买入持有
            returns = test_data["close"].pct_change().dropna()
            total_return = (test_data["close"].iloc[-1] / test_data["close"].iloc[0]) - 1
            sharpe_ratio = np.mean(returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0
            max_drawdown = 0.1  # 模拟值
            win_rate = 0.6  # 模拟值

            return {
                "total_return": total_return,
                "sharpe_ratio": sharpe_ratio,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
            }

        # 执行交叉验证
        cv_results = self.evaluator.purged_walk_forward("simple_strategy", simple_strategy, self.test_data, n_splits=5)

        # 验证结果
        self.assertIsInstance(cv_results, dict)
        self.assertIn("avg_total_return", cv_results)
        self.assertIn("avg_sharpe_ratio", cv_results)
        self.assertIn("n_successful_folds", cv_results)

    def test_perform_significance_test(self):
        """测试显著性检验功能"""
        # 确保metrics_history为空
        self.evaluator.metrics_history = {}

        # 生成测试数据 - 使用固定值确保稳定性
        for i in range(5):
            # 策略组A结果 (基础策略)
            strategy_a_results = self.backtest_results.copy()
            strategy_a_results["total_return"] = 0.25 + (i * 0.01)
            strategy_a_results["returns"] = [0.015 + (i * 0.001) for _ in range(50)]
            self.evaluator.evaluate_strategy(f"strategy_a_{i}", strategy_a_results)

            # 策略组B结果 (优化策略)
            strategy_b_results = self.backtest_results.copy()
            strategy_b_results["total_return"] = 0.35 + (i * 0.01)
            strategy_b_results["returns"] = [0.025 + (i * 0.001) for _ in range(50)]
            self.evaluator.evaluate_strategy(f"strategy_b_{i}", strategy_b_results)

        # 定义策略组
        strategy_group_a = [f"strategy_a_{i}" for i in range(5)]
        strategy_group_b = [f"strategy_b_{i}" for i in range(5)]

        # 执行显著性检验
        test_results = self.evaluator.perform_significance_test(strategy_group_a, strategy_group_b, "total_return")

        # 验证结果
        self.assertIsInstance(test_results, dict)
        self.assertIn("t_stat", test_results)
        self.assertIn("p_value", test_results)
        self.assertIn("cohen_d", test_results)
        self.assertIn("a_sample_size", test_results)
        self.assertIn("b_sample_size", test_results)
        self.assertEqual(test_results["a_sample_size"], 5)
        self.assertEqual(test_results["b_sample_size"], 5)
        self.assertLess(test_results["p_value"], 0.05, "策略组差异应具有统计显著性")
        self.assertGreater(test_results["cohen_d"], 0, "策略组B应优于策略组A")
        self.assertGreater(abs(test_results["cohen_d"]), 0.5, "应有较大的效应量")

    def test_generate_report(self):
        """测试生成评估报告功能"""
        # 评估策略
        self.evaluator.evaluate_strategy("test_strategy", self.backtest_results)

        # 生成报告
        report_path = os.path.join("results", "test_evaluation_report.md")
        os.makedirs("results", exist_ok=True)
        success = self.evaluator.generate_report(report_path)

        # 验证报告是否生成成功
        self.assertTrue(success)
        self.assertTrue(os.path.exists(report_path))

        # 清理测试文件
        os.remove(report_path)
        if len(os.listdir("results")) == 0:
            os.rmdir("results")

    def test_set_market_environment(self):
        """测试设置市场环境功能"""
        # 定义市场环境
        market_env = {"trend_up": 0.8, "trend_down": 0.2, "volatile": 0.3, "range_bound": 0.1}

        # 设置市场环境
        self.evaluator.set_market_environment(market_env)

        # 评估策略
        evaluation_with_env = self.evaluator.evaluate_strategy("test_strategy_env", self.backtest_results)

        # 验证评估结果
        self.assertIsInstance(evaluation_with_env, dict)
        self.assertIn("reward_score", evaluation_with_env)


if __name__ == "__main__":
    unittest.main()

import json
import os
import shutil
import unittest

from unittest.mock import MagicMock, patch

from backtest.engine.backtest_engine import BacktestEngine
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.hyperparameter_optimizer import HyperparameterOptimizer


class TestHyperparameterOptimizer(unittest.TestCase):

    def setUp(self):
        """测试前准备"""
        self.test_dir = "temp_test_hpo"
        os.makedirs(self.test_dir, exist_ok=True)

        # 1. 创建模拟的 BacktestEngine 和 SSOTEvaluator
        self.mock_backtest_engine = MagicMock(spec=BacktestEngine)
        self.mock_evaluator = MagicMock(spec=SSOTEvaluator)

        # 从 mock_backtest_engine 中模拟 ConfigManager
        self.mock_config_manager = MagicMock()
        self.mock_config_manager.config_dir = self.test_dir
        self.mock_backtest_engine.config_manager = self.mock_config_manager


        # 2. 创建临时的回测和HPO配置文件
        self.strategy_config_path = os.path.join(self.test_dir, "strategy_config.json")
        with open(self.strategy_config_path, 'w') as f:
            json.dump({
                "backtest": {
                    "start_date": "2023-01-01",
                    "end_date": "2023-01-31",
                    "initial_capital": 100000
                },
                "strategy": {"name": "mock_strategy"},
                "reporting": {"generate_plots": False, "output_dir": self.test_dir}
            }, f)

        # 创建hpo子目录
        hpo_dir = os.path.join(self.test_dir, "hpo")
        os.makedirs(hpo_dir, exist_ok=True)
        self.hpo_config_path = os.path.join(hpo_dir, "hpo_config.json")
        with open(self.hpo_config_path, 'w') as f:
            json.dump({
                "hpo_settings": {
                    "study_name": "test_study",
                    "direction": "maximize",
                    "storage": None,
                    "load_if_exists": False
                },
                "param_space": {
                    "window": {"type": "int", "low": 5, "high": 20}
                }
            }, f)

    def tearDown(self):
        """测试后清理"""
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    @patch('strategies.hyperparameter_optimizer.BacktestEngine')
    @patch('strategies.hyperparameter_optimizer.SSOTEvaluator')
    def test_hpo_runs_with_new_api(self, MockSSOTEvaluator, MockBacktestEngine):
        """测试 HPO 是否能正确调用新版 API 并处理结果"""
        # --- Mock 依赖项的行为 ---
        # Mock BacktestEngine
        mock_engine_instance = MockBacktestEngine.return_value
        mock_engine_instance.run_backtest.return_value = {"metrics": {"sharpe_ratio": 1.5}}
        mock_report_dir = os.path.join(self.test_dir, "trial_0", "report")
        os.makedirs(mock_report_dir, exist_ok=True)
        mock_engine_instance.generate_report.return_value = mock_report_dir

        # Mock SSOTEvaluator
        mock_evaluator_instance = MockSSOTEvaluator.return_value
        mock_evaluator_instance.evaluate.return_value = {"reward_score": 1.5}

        # 在模拟的报告目录中创建一个假的 standard_report.json
        mock_report_path = os.path.join(mock_report_dir, "standard_report.json")
        with open(mock_report_path, 'w') as f:
            json.dump({"metrics": {"sharpe_ratio": 1.5, "total_return": 0.1}}, f)

        # --- 初始化并运行 HPO ---
        # 注意：现在 HPO 内部会自己创建 BacktestEngine 和 SSOTEvaluator 的实例
        # 我们通过 patch 来控制这些实例的行为
        hpo = HyperparameterOptimizer(
            backtest_engine=self.mock_backtest_engine,
            evaluator=self.mock_evaluator,
            results_path=self.test_dir
        )

        # 运行优化
        best_params, best_score = hpo.run_optimization(
            strategy_config_name="strategy_config.json",
            hpo_config_name="hpo_config.json",
            n_trials=1
        )

        # --- 断言 ---
        # 1. 检查 HPO 是否正确返回了最佳结果
        self.assertIsNotNone(best_params)
        self.assertIn("window", best_params)
        self.assertEqual(best_score, 1.5)

        # 2. 检查是否创建了结果文件
        self.assertTrue(os.path.exists(os.path.join(self.test_dir, "best_params.json")))
        self.assertTrue(os.path.exists(os.path.join(self.test_dir, "study_info.json")))
        self.assertTrue(os.path.exists(os.path.join(self.test_dir, "optimization_history.json")))

if __name__ == '__main__':
    unittest.main()

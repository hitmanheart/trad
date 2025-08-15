import unittest

import numpy as np
import pandas as pd

from strategies.adaptive_threshold_system import AdaptiveThresholdSystem
from strategies.market_env_judge import MarketEnvJudge


class TestAdaptiveThresholdSystem(unittest.TestCase):
    """
    自适应阈值系统测试类
    """

    def setUp(self):
        """
        测试前准备数据
        """
        # 创建测试数据
        self.dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="B")
        self.n_days = len(self.dates)

        # 市场数据
        self.market_data = pd.DataFrame(
            {
                "trade_date": self.dates,
                "open": np.random.rand(self.n_days) * 100 + 1000,
                "high": np.random.rand(self.n_days) * 100 + 1050,
                "low": np.random.rand(self.n_days) * 100 + 950,
                "close": np.random.rand(self.n_days) * 100 + 1000,
                "volume": np.random.rand(self.n_days) * 1000000 + 500000,
            }
        )

        # 风险指标数据
        self.risk_metrics = pd.DataFrame(
            {
                "trade_date": self.dates,
                "volatility": np.random.rand(self.n_days) * 0.05 + 0.01,
                "skewness": np.random.rand(self.n_days) * 2 - 1,
                "kurtosis": np.random.rand(self.n_days) * 3 + 2,
                "var_95": np.random.rand(self.n_days) * 0.03 + 0.01,
            }
        )

        # 阈值数据
        self.threshold_data = pd.DataFrame(
            {"trade_date": self.dates, "target_threshold": np.random.rand(self.n_days) * 0.1 + 0.02}
        )

        # 初始化系统配置
        self.config = {"model_type": "ridge", "train_ratio": 0.7, "hyperopt_trials": 10, "update_frequency": 10}

    def test_initialization(self):
        """
        测试系统初始化
        """
        system = AdaptiveThresholdSystem(self.config)
        self.assertIsNotNone(system)
        self.assertIsNotNone(system.market_judge)
        self.assertIsNotNone(system.model)
        self.assertEqual(system.config, self.config)
        self.assertEqual(system.update_count, 0)
        self.assertEqual(len(system.threshold_cache), 5)

    def test_model_initialization(self):
        """
        测试模型初始化
        """
        system = AdaptiveThresholdSystem(self.config)
        model = system._initialize_model()
        self.assertIsNotNone(model)
        self.assertEqual(model.__class__.__name__, "Ridge")

        # 测试不支持的模型类型
        system = AdaptiveThresholdSystem({"model_type": "invalid"})
        model = system._initialize_model()
        self.assertIsNotNone(model)
        self.assertEqual(model.__class__.__name__, "Ridge")

    def test_setup_optimizer(self):
        """
        测试优化器设置
        """
        system = AdaptiveThresholdSystem(self.config)
        param_space = {
            "alpha": {"type": "float", "low": 0.1, "high": 10.0},
            "fit_intercept": {"type": "categorical", "choices": [True, False]},
        }
        system.setup_optimizer(param_space)
        self.assertIsNotNone(system.optimizer)

    def test_optimize_hyperparameters(self):
        """
        测试超参数优化
        """
        system = AdaptiveThresholdSystem(self.config)
        param_space = {
            "alpha": {"type": "float", "low": 0.1, "high": 10.0},
            "fit_intercept": {"type": "categorical", "choices": [True, False]},
        }
        system.setup_optimizer(param_space)
        best_params = system.optimize_hyperparameters(5)
        self.assertIsNotNone(best_params)
        self.assertIn("alpha", best_params)
        self.assertIn("fit_intercept", best_params)

    def test_train_model(self):
        """
        测试模型训练
        """
        system = AdaptiveThresholdSystem(self.config)
        # 首先需要训练市场环境判断器
        market_judge = MarketEnvJudge()
        # 为了简化测试，我们直接使用系统内置的market_judge
        # 这里我们假设市场环境判断器已经训练好了
        success = system.train_model(self.market_data, self.risk_metrics, self.threshold_data)
        self.assertTrue(success)
        self.assertGreater(system.update_count, 0)
        # 检查是否有训练的市场状态
        self.assertTrue(len(system.trained_market_states) > 0)
        # 检查阈值缓存是否有模型
        for state in system.trained_market_states:
            self.assertIn(state, system.threshold_cache)
            self.assertIn("model", system.threshold_cache[state])
            self.assertIn("feature_columns", system.threshold_cache[state])

    def test_get_adaptive_threshold(self):
        """
        测试获取自适应阈值
        """
        system = AdaptiveThresholdSystem(self.config)
        # 训练模型
        system.train_model(self.market_data, self.risk_metrics, self.threshold_data)
        # 获取当前阈值
        current_market_data = self.market_data.tail(1)
        current_risk_metrics = self.risk_metrics.tail(1)
        threshold, info = system.get_adaptive_threshold(current_market_data, current_risk_metrics)
        # 检查阈值是否在合理范围内
        self.assertGreaterEqual(threshold, 0.01)
        self.assertLessEqual(threshold, 0.2)
        # 检查info是否包含必要信息
        self.assertIn("market_state", info)
        self.assertIn("confidence", info)
        self.assertIn("state_probs", info)
        self.assertIn("source", info)

    def test_update_models_if_needed(self):
        """
        测试模型更新逻辑
        """
        system = AdaptiveThresholdSystem(self.config)
        # 初始状态不应更新
        system.update_models_if_needed(self.market_data, self.risk_metrics, self.threshold_data)
        self.assertEqual(system.update_count, 0)

        # 模拟达到更新频率
        system.update_count = self.config["update_frequency"]
        system.update_models_if_needed(self.market_data, self.risk_metrics, self.threshold_data)
        self.assertEqual(system.update_count, self.config["update_frequency"] + 1)


if __name__ == "__main__":
    unittest.main()

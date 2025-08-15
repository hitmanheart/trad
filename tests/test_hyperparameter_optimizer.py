import os
import tempfile
import unittest

import numpy as np
import pandas as pd

from strategies.evolutionary_optimizer import AIEvolutionaryFramework, RewardMechanism
from strategies.hyperparameter_optimizer import HyperparameterOptimizer
from strategies.market_env_judge import MarketEnvJudge


# 模拟环境创建函数
def mock_env_creator():
    class MockEnv:
        def __init__(self):
            self.data = pd.DataFrame(np.random.randn(100, 5), columns=["open", "high", "low", "close", "volume"])
            self.current_step = 0
            self.max_steps = 20

        def reset(self):
            self.current_step = 0
            return self.data.iloc[self.current_step].values

        def step(self, action):
            self.current_step += 1
            done = self.current_step >= self.max_steps
            reward = (
                self.data.iloc[self.current_step]["close"] - self.data.iloc[self.current_step - 1]["close"]
            ) / self.data.iloc[self.current_step - 1]["close"]
            return self.data.iloc[self.current_step].values, reward, done, {}

        def get_market_data(self):
            return self.data

    return MockEnv()


# 模拟策略类
class MockStrategy:
    def __init__(self, params=None):
        self.params = params or {"threshold": 0, "window_size": 10}

    def make_decision(self, obs):
        # 简单策略：基于参数决定买入或卖出
        if obs[3] > self.params.get("threshold", 0):
            return 1  # 买入
        else:
            return 0  # 卖出

    def update_parameters(self, params):
        self.params.update(params)

    def create_environment(self, data):
        # 创建模拟环境
        class MockEnv:
            def __init__(self, data):
                self.data = data
                self.current_step = 0
                self.max_steps = len(data) - 1

            def reset(self):
                self.current_step = 0
                return self.data.iloc[self.current_step].values

            def step(self, action):
                self.current_step += 1
                done = self.current_step >= self.max_steps
                reward = (
                    self.data.iloc[self.current_step]["close"] - self.data.iloc[self.current_step - 1]["close"]
                ) / self.data.iloc[self.current_step - 1]["close"]
                return self.data.iloc[self.current_step].values, reward, done, {}

        return MockEnv(data)

    def save_model(self, path):
        # 模拟保存模型
        pass


# 模拟策略创建函数
def mock_strategy_creator(params=None):
    return MockStrategy(params)


class TestHyperparameterOptimizer(unittest.TestCase):
    def setUp(self):
        # 参数空间
        self.param_space = {
            "threshold": {"type": "float", "low": -0.5, "high": 0.5},
            "window_size": {"type": "int", "low": 5, "high": 20},
            "strategy_type": {"type": "categorical", "choices": ["mean_reversion", "trend_following"]},
        }

        # 创建市场环境评估器
        self.market_judge = MarketEnvJudge()

        # 创建奖励机制
        self.reward_mechanism = RewardMechanism()

        def return_reward(total_return, **kwargs):
            return total_return

        self.reward_mechanism.add_reward_function(return_reward, weight=0.5)

        # 创建模拟数据提供器
        class MockDataProvider:
            def get_latest_data(self):
                return pd.DataFrame(np.random.randn(100, 5), columns=["open", "high", "low", "close", "volume"])

            def get_test_data(self):
                return pd.DataFrame(np.random.randn(50, 5), columns=["open", "high", "low", "close", "volume"])

        # 创建模拟回测引擎
        class MockBacktestEngine:
            def backtest(self, strategy, data):
                # 简单回测实现
                returns = []
                for i in range(1, len(data)):
                    returns.append((data.iloc[i]["close"] - data.iloc[i - 1]["close"]) / data.iloc[i - 1]["close"])
                return {
                    "total_return": sum(returns),
                    "sharpe": np.mean(returns) / (np.std(returns) + 1e-8) * np.sqrt(252),
                }

        self.data_provider = MockDataProvider()
        self.backtest_engine = MockBacktestEngine()

        # 创建进化框架
        self.evolutionary_framework = AIEvolutionaryFramework(
            strategy_classes={"mock_strategy": mock_strategy_creator},
            data_provider=self.data_provider,
            backtest_engine=self.backtest_engine,
        )
        # 添加自定义奖励机制
        for i in range(len(self.reward_mechanism.reward_functions)):
            func = self.reward_mechanism.reward_functions[i]
            weight = self.reward_mechanism.weights[i]
            self.evolutionary_framework.add_custom_reward(func, weight)

    def test_basic_optimization(self):
        print("Testing basic hyperparameter optimization")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator, strategy_creator=mock_strategy_creator, param_space=self.param_space
        )

        # 设置优化配置
        optimizer.setup_hyperparameter_optimization(
            objective_type="sharpe", direction="maximize", pruner_type="asha", sampler_type="tpe"
        )

        # 执行优化（少量试验以快速完成测试）
        best_params, best_score = optimizer.optimize(n_trials=5, n_jobs=1)

        # 验证结果
        self.assertIsNotNone(best_params)
        self.assertGreater(best_score, -np.inf)
        print(f"Basic optimization test completed. Best score: {best_score:.4f}, Best params: {best_params}")

    def test_market_adaptive_optimization(self):
        print("Testing market adaptive hyperparameter optimization")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator,
            strategy_creator=mock_strategy_creator,
            param_space=self.param_space,
            market_judge=self.market_judge,
        )

        # 设置优化配置，启用市场自适应
        optimizer.setup_hyperparameter_optimization(
            objective_type="sharpe", direction="maximize", pruner_type="asha", sampler_type="tpe", market_adaptive=True
        )

        # 执行优化（少量试验以快速完成测试）
        best_params, best_score = optimizer.optimize(n_trials=5, n_jobs=1)

        # 验证结果
        self.assertIsNotNone(best_params)
        self.assertGreater(best_score, -np.inf)
        print(f"Market adaptive optimization test completed. Best score: {best_score:.4f}, Best params: {best_params}")

    def test_integration_with_evolutionary_framework(self):
        print("Testing integration with evolutionary framework")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator,
            strategy_creator=mock_strategy_creator,
            param_space=self.param_space,
            evolutionary_framework=self.evolutionary_framework,
        )

        # 设置优化配置
        optimizer.setup_hyperparameter_optimization(
            objective_type="return", direction="maximize", pruner_type="none", sampler_type="random"
        )

        # 执行优化
        best_params, best_score = optimizer.optimize(n_trials=5, n_jobs=1)

        # 验证进化框架是否已更新
        self.assertTrue(hasattr(self.evolutionary_framework, "strategies"))
        self.assertIn("mock_strategy", self.evolutionary_framework.strategies)

    def test_custom_objective(self):
        print("Testing custom objective function")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator,
            strategy_creator=mock_strategy_creator,
            param_space=self.param_space,
            market_judge=self.market_judge,
        )

        # 设置优化配置，使用自定义目标函数
        optimizer.setup_hyperparameter_optimization(
            objective_type="custom",
            direction="maximize",
            pruner_type="none",
            sampler_type="random",
            market_adaptive=True,
        )

        # 执行优化
        best_params, best_score = optimizer.optimize(n_trials=5, n_jobs=1)

        # 验证结果
        self.assertIsNotNone(best_params)
        self.assertGreater(best_score, -np.inf)
        print(f"Custom objective test completed. Best score: {best_score:.4f}, Best params: {best_params}")

    def test_parameter_importance(self):
        print("Testing parameter importance analysis")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator, strategy_creator=mock_strategy_creator, param_space=self.param_space
        )

        # 设置优化配置
        optimizer.setup_hyperparameter_optimization(
            objective_type="sharpe", direction="maximize", pruner_type="none", sampler_type="tpe"
        )

        # 执行优化
        best_params, best_score = optimizer.optimize(n_trials=10, n_jobs=1)

        # 获取优化报告
        report = optimizer.get_optimization_report()

        # 验证参数重要性是否存在（可能为None，取决于optuna版本）
        self.assertIn("param_importance", report)
        print("Parameter importance test completed")

    def test_optimization_plots(self):
        print("Testing optimization plotting functions")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator, strategy_creator=mock_strategy_creator, param_space=self.param_space
        )

        # 设置优化配置
        optimizer.setup_hyperparameter_optimization(
            objective_type="sharpe", direction="maximize", pruner_type="none", sampler_type="random"
        )

        # 执行优化
        best_params, best_score = optimizer.optimize(n_trials=5, n_jobs=1)

        # 测试绘制优化历史
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp_file:
            history_plot = optimizer.plot_optimization_history(save_path=tmp_file.name)
            self.assertTrue(os.path.exists(tmp_file.name))
            try:
                os.unlink(tmp_file.name)
            except PermissionError:
                # 在Windows系统上，文件可能被其他进程占用
                print(f"Warning: Could not delete temporary file {tmp_file.name}")

        # 测试绘制参数重要性（可能返回None）
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp_file:
            importance_plot = optimizer.plot_param_importance(save_path=tmp_file.name)
            # 不强制要求成功，因为参数重要性可能不可用
            if importance_plot is not None:
                self.assertTrue(os.path.exists(tmp_file.name))
                try:
                    os.unlink(tmp_file.name)
                except PermissionError:
                    # 在Windows系统上，文件可能被其他进程占用
                    print(f"Warning: Could not delete temporary file {tmp_file.name}")

        print("Optimization plotting functions test completed")

    def test_export_best_strategy(self):
        print("Testing export best strategy")
        # 创建优化器
        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator, strategy_creator=mock_strategy_creator, param_space=self.param_space
        )

        # 设置优化配置
        optimizer.setup_hyperparameter_optimization(
            objective_type="sharpe", direction="maximize", pruner_type="none", sampler_type="random"
        )

        # 执行优化
        best_params, best_score = optimizer.optimize(n_trials=5, n_jobs=1)

        # 测试导出最佳策略
        with tempfile.TemporaryDirectory() as tmp_dir:
            export_path = os.path.join(tmp_dir, "best_strategy.pkl")
            result = optimizer.export_best_strategy(export_path)
            # 我们的模拟策略有save_model方法，所以应该返回True
            self.assertTrue(result)

        print("Export best strategy test completed")
        self.assertIsNotNone(self.evolutionary_framework.strategies["mock_strategy"].params)
        print(
            f"Integration test completed. Evolutionary framework strategy has params: {self.evolutionary_framework.strategies['mock_strategy'].params}"
        )

    def tearDown(self):
        # 清理临时文件
        pass


if __name__ == "__main__":
    unittest.main()

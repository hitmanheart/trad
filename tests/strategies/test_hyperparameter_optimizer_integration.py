"""
超参数优化器集成测试
测试新的API契约和BacktestEngine/SSOTEvaluator集成
"""

from unittest.mock import Mock

from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.hyperparameter_optimizer import HyperparameterOptimizer


class TestHyperparameterOptimizerIntegration:
    """测试HyperparameterOptimizer的新API集成"""

    def test_backtest_mode_initialization(self):
        """测试BacktestEngine模式初始化"""
        mock_engine = Mock()
        mock_evaluator = Mock()

        optimizer = HyperparameterOptimizer(backtest_engine=mock_engine, evaluator=mock_evaluator)

        assert optimizer._is_backtest_mode is True
        assert optimizer.backtest_engine == mock_engine
        assert optimizer.evaluator == mock_evaluator

    def test_traditional_mode_initialization(self):
        """测试传统模式初始化"""
        mock_env_creator = Mock()
        mock_strategy_creator = Mock()
        param_space = {"test_param": {"type": "float", "low": 0.1, "high": 1.0}}

        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator,
            strategy_creator=mock_strategy_creator,
            param_space=param_space,
        )

        assert optimizer._is_backtest_mode is False
        assert optimizer.env_creator == mock_env_creator
        assert optimizer.strategy_creator == mock_strategy_creator

    def test_run_optimization_with_backtest_engine(self):
        """测试使用BacktestEngine的run_optimization方法"""
        mock_engine = Mock()
        mock_evaluator = Mock()

        # 模拟回测结果和评估得分
        mock_engine.run_backtest.return_value = {"returns": [0.1, 0.2, 0.15]}
        mock_evaluator.evaluate.return_value = 0.85

        optimizer = HyperparameterOptimizer(
            backtest_engine=mock_engine,
            evaluator=mock_evaluator,
            param_space={"test_param": {"type": "float", "low": 0.1, "high": 1.0}},
        )

        # 运行优化（使用少量试验以加快测试）
        best_params, best_score = optimizer.run_optimization(n_trials=2)

        assert isinstance(best_params, dict)
        assert isinstance(best_score, float)
        assert best_score == 0.85

        # 验证BacktestEngine和SSOTEvaluator被调用
        assert mock_engine.run_backtest.called
        assert mock_evaluator.evaluate.called

    def test_run_optimization_with_parameter_overrides(self):
        """测试带参数覆盖的run_optimization方法"""
        mock_engine = Mock()
        mock_evaluator = Mock()
        mock_evaluator.evaluate.return_value = 0.75

        optimizer = HyperparameterOptimizer(
            backtest_engine=mock_engine,
            evaluator=mock_evaluator,
            param_space={"base_param": {"type": "float", "low": 0.1, "high": 1.0}},
        )

        parameter_overrides = {"override_param": 0.5}
        best_params, best_score = optimizer.run_optimization(
            parameter_overrides=parameter_overrides, n_trials=2
        )

        # 验证参数覆盖被正确传递
        call_args = mock_engine.run_backtest.call_args[0][0]
        assert "override_param" in call_args
        assert call_args["override_param"] == 0.5

    def test_evaluate_with_backtest_engine_error_handling(self):
        """测试BacktestEngine评估的错误处理"""
        mock_engine = Mock()
        mock_evaluator = Mock()

        # 模拟BacktestEngine抛出异常
        mock_engine.run_backtest.side_effect = Exception("Backtest failed")

        optimizer = HyperparameterOptimizer(backtest_engine=mock_engine, evaluator=mock_evaluator)

        # 评估应该返回-inf而不是抛出异常
        score = optimizer._evaluate_with_backtest_engine({"test": 1.0})
        assert score == float("-inf")

    def test_backward_compatibility_with_traditional_mode(self):
        """测试与传统模式的向后兼容性"""
        mock_env_creator = Mock()
        mock_strategy_creator = Mock()
        mock_env = Mock()
        mock_env.sharpe_ratio = 1.2

        mock_env_creator.return_value = mock_env

        optimizer = HyperparameterOptimizer(
            env_creator=mock_env_creator,
            strategy_creator=mock_strategy_creator,
            param_space={"test_param": {"type": "float", "low": 0.1, "high": 1.0}},
            objective_type="sharpe",
        )

        # 传统模式应该仍然工作
        score = optimizer._evaluate_with_env_creator({"test_param": 0.5})
        assert score == 1.2

        # 验证传统流程被调用
        mock_env_creator.assert_called_once()
        mock_strategy_creator.assert_called_once()


class TestAIEvolutionaryFrameworkIntegration:
    """测试AIEvolutionaryFramework的集成修复"""

    def test_run_evolutionary_cycle_calls_correct_method(self):
        """测试run_evolutionary_cycle调用正确的ParameterOptimizer方法"""

        mock_engine = Mock()
        mock_evaluator = Mock()
        mock_hpo = Mock()
        mock_evo = Mock()

        # 模拟ParameterOptimizer的run_optimization方法
        mock_evo.run_optimization.return_value = ({"best_param": 0.8}, 0.95)

        framework = AIEvolutionaryFramework(
            backtest_engine=mock_engine,
            evaluator=mock_evaluator,
            hyperparameter_optimizer=mock_hpo,
            evolutionary_optimizer=mock_evo,
        )

        result = framework.run_evolutionary_cycle(generations=5)

        # 验证调用了正确的方法
        mock_evo.run_optimization.assert_called_once()
        call_args = mock_evo.run_optimization.call_args
        assert call_args[1]["n_generations"] == 5
        assert "evaluate_individual_func" in call_args[1]

        # 验证返回结果格式
        assert "best_params" in result
        assert "best_score" in result
        assert result["best_params"] == {"best_param": 0.8}
        assert result["best_score"] == 0.95

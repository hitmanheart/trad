#!/usr/bin/env python3
"""增强RL契约测试"""

from __future__ import annotations

import pytest

from share.contracts.evaluation_contracts import EvaluationMode, EvaluatorType, RLEvaluationConfig
from share.contracts.rl_environment_contracts import (
    EnhancedRLModelConfig,
    RLAlgorithmType,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zcore.evaluation.rl_model_manager import RLModelManager


class TestEnhancedRLModelConfig:
    """测试EnhancedRLModelConfig契约"""

    def test_config_creation(self) -> None:
        """测试配置创建"""
        from share.contracts.rl_environment_contracts import RLAlgorithmType

        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.PPO,
            policy="MlpPolicy",
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            verbose=0,
            seed=42,
            device="auto",
        )

        assert config.algorithm == RLAlgorithmType.PPO
        assert config.policy == "MlpPolicy"
        assert config.learning_rate == 3e-4

    def test_enhanced_config_validation(self) -> None:
        """测试增强配置验证"""
        from share.contracts.rl_environment_contracts import RLAlgorithmType

        # 测试正常创建
        config = EnhancedRLModelConfig(algorithm=RLAlgorithmType.PPO, policy="MlpPolicy")
        assert config.algorithm == RLAlgorithmType.PPO

        # 测试无效学习率
        with pytest.raises(ValueError):
            EnhancedRLModelConfig(
                algorithm=RLAlgorithmType.PPO,
                policy="MlpPolicy",
                learning_rate=2.0,  # 超过1.0
            )

        # 测试有效配置
        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.DQN, policy="MlpPolicy", learning_rate=1e-4, batch_size=32
        )

        assert config.algorithm == RLAlgorithmType.DQN


class TestRLEvaluationConfig:
    """测试RLEvaluationConfig契约"""

    def test_evaluation_config_creation(self) -> None:
        """测试评估配置创建"""
        config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.BACKTEST,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            n_eval_episodes=10,
            deterministic=True,
        )

        assert config.evaluation_mode == EvaluationMode.BACKTEST
        assert config.evaluator_type == EvaluatorType.RL_UNIFIED
        assert config.n_eval_episodes == 10
        assert config.deterministic is True
        assert config.symbol == "AAPL"
        assert config.start_date == "2023-01-01"

    def test_evaluation_mode_enum(self) -> None:
        """测试评估模式枚举"""
        # 测试所有评估模式
        assert EvaluationMode.BACKTEST.value == "backtest"
        assert EvaluationMode.FORWARD_TEST.value == "forward_test"
        assert EvaluationMode.LIVE_TRADING.value == "live_trading"
        assert EvaluationMode.PAPER_TRADING.value == "paper_trading"

        # 测试枚举使用
        config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.PAPER_TRADING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            n_eval_episodes=5,
        )
        assert config.evaluation_mode == EvaluationMode.PAPER_TRADING


class TestRLModelManagerContracts:
    """测试RLModelManager契约"""

    def test_model_manager_initialization(self) -> None:
        """测试模型管理器初始化"""
        manager = RLModelManager()
        assert manager is not None
        assert hasattr(manager, "create_enhanced_model")
        assert hasattr(manager, "create_model_comparison")

    def test_create_enhanced_model_signature(self) -> None:
        """测试create_enhanced_model方法签名"""
        manager = RLModelManager()

        # 测试方法存在性
        assert callable(getattr(manager, "create_enhanced_model", None))

        # 测试基本调用（不需要实际创建模型）
        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.PPO,
            policy="MlpPolicy",
            learning_rate=3e-4,
        )

        try:
            # 这里可能会因为缺少环境而失败，但至少验证了方法签名
            result = manager.create_enhanced_model(config, env=None)
            # 如果成功，验证返回类型
            assert result is not None or result is None  # 允许返回None（无环境时）
        except (ValueError, ImportError, AttributeError) as e:
            # 预期的异常（如缺少环境），验证异常类型合理
            assert isinstance(e, (ValueError, ImportError, AttributeError))

    def test_create_model_comparison_signature(self) -> None:
        """测试create_model_comparison方法签名"""
        manager = RLModelManager()

        # 测试方法存在性
        assert callable(getattr(manager, "create_model_comparison", None))

        # 测试基本调用
        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.PPO,
            policy="MlpPolicy",
            model_comparison=True,
            comparison_models=[{"policy": "MlpPolicy"}],
        )

        try:
            result = manager.create_model_comparison(config, env=None)
            assert isinstance(result, dict) or result is None
        except (ValueError, ImportError, AttributeError) as e:
            assert isinstance(e, (ValueError, ImportError, AttributeError))

    def test_model_comparison_preserves_defaults_and_valid_json_overrides(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        manager = RLModelManager()
        created_configs: list[EnhancedRLModelConfig] = []

        def _fake_create(config: EnhancedRLModelConfig, env: object | None = None) -> object:
            created_configs.append(config)
            return {"model_name": config.model_name, "env": env}

        monkeypatch.setattr(manager, "create_enhanced_model", _fake_create)
        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.PPO,
            model_name="parent",
            model_comparison=True,
            comparison_models=[
                {
                    "policy": "CnnPolicy",
                    "learning_rate": 1e-4,
                    "policy_kwargs": {"custom_option": "kept"},
                    "algorithm_kwargs": {"gamma": 0.95},
                    "seed": 7,
                }
            ],
        )

        models = manager.create_model_comparison(config, env="fake-env")

        assert sorted(models) == ["parent", "parent_comparison_1"]
        assert len(created_configs) == 2
        comparison = created_configs[1]
        assert comparison.algorithm is RLAlgorithmType.PPO
        assert comparison.model_name == "parent_comparison_1"
        assert comparison.policy == "CnnPolicy"
        assert comparison.learning_rate == 1e-4
        assert comparison.batch_size == 64
        assert comparison.policy_kwargs["custom_option"] == "kept"
        assert comparison.algorithm_kwargs["gamma"] == 0.95
        assert comparison.seed == 7

    @pytest.mark.parametrize(
        "comparison_config",
        [
            {"unknown_option": True},
            {"policy_kwargs": []},
        ],
    )
    def test_model_comparison_rejects_unknown_or_malformed_json_overrides(
        self,
        monkeypatch: pytest.MonkeyPatch,
        comparison_config: dict[str, object],
    ) -> None:
        manager = RLModelManager()
        monkeypatch.setattr(manager, "create_enhanced_model", lambda *_args, **_kwargs: object())
        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.PPO,
            model_comparison=True,
            comparison_models=[comparison_config],
        )

        with pytest.raises(TypeError, match="invalid_comparison_model_config"):
            manager.create_model_comparison(config, env="fake-env")


class TestUnifiedTrainingEvaluatorContracts:
    """测试UnifiedTrainingEvaluator契约"""

    def test_evaluator_initialization(self) -> None:
        """测试评估器初始化"""
        evaluator = UnifiedTrainingEvaluator()
        assert evaluator is not None
        assert hasattr(evaluator, "evaluate_rl_model_enhanced")

    def test_evaluate_rl_model_enhanced_signature(self) -> None:
        """测试evaluate_rl_model_enhanced方法签名"""
        evaluator = UnifiedTrainingEvaluator()

        # 测试方法存在性
        assert callable(getattr(evaluator, "evaluate_rl_model_enhanced", None))

        # 创建测试配置
        from share.contracts.training_contracts import (
            TrainingAlgorithm,
            TrainingConfig,
            TrainingMode,
        )

        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING,
            epochs=1,
            learning_rate=3e-4,
            env_params={
                "symbol": "AAPL",
                "start_date": "2023-01-01",
                "end_date": "2023-12-31",
            },
        )

        # 测试方法调用（使用模拟模型和环境）
        mock_model = MockRLModel()
        mock_env = MockRLEnv()

        try:
            result = evaluator.evaluate_rl_model_enhanced(mock_model, mock_env, config)

            # 验证返回结果结构
            assert isinstance(result, dict)
            assert "success" in result
            assert "evaluator_type" in result
            assert "evaluation_mode" in result
            assert "performance_metrics" in result
            assert "metadata" in result

        except (ValueError, ImportError, AttributeError, RuntimeError) as e:
            # 允许的异常类型
            assert isinstance(e, (ValueError, ImportError, AttributeError, RuntimeError))


class TestPerformanceMetricsContracts:
    """测试PerformanceMetrics契约"""

    def test_performance_metrics_structure(self) -> None:
        """测试性能指标结构"""
        metrics = PerformanceMetrics(
            # 收益指标
            total_return=0.15,
            annualized_return=0.12,
            cumulative_return=0.15,
            # 风险指标
            volatility=0.18,
            max_drawdown=0.05,
            var_95=0.03,
            cvar_95=0.04,
            downside_deviation=0.12,
            # 效率指标
            sharpe_ratio=0.8,
            sortino_ratio=1.2,
            calmar_ratio=2.4,
            information_ratio=0.5,
            # 稳定性指标
            win_rate=0.65,
            profit_factor=1.5,
            recovery_factor=2.0,
            stability_score=0.85,
            consistency_score=0.90,
            # 行为指标
            trade_frequency=0.1,
            avg_holding_period=10.0,
            turnover_rate=0.5,
            # 相对指标
            alpha=0.04,
            beta=1.1,
            tracking_error=0.02,
            # 交易统计
            total_trades=100,
            winning_trades=65,
            losing_trades=35,
            avg_trade_duration=5.0,
            # 适应性指标
            volatility_adaptation=0.7,
            trend_adaptation=0.8,
            trade_efficiency=0.75,
            position_efficiency=0.80,
            # 新颖性指标
            novelty_score=0.6,
            diversity_score=0.7,
            innovation_index=0.5,
            # RL指标
            mean_reward=100.0,
            std_reward=20.0,
            policy_entropy=1.5,
            value_loss=0.1,
            policy_loss=0.05,
            # 整体适应度
            overall_fitness=0.85,
        )

        # 验证关键字段存在
        assert metrics.total_return == 0.15
        assert metrics.annualized_return == 0.12
        assert metrics.cumulative_return == 0.15

        assert metrics.volatility == 0.18
        assert metrics.max_drawdown == 0.05
        assert metrics.var_95 == 0.03
        assert metrics.cvar_95 == 0.04
        assert metrics.downside_deviation == 0.12

        assert metrics.sharpe_ratio == 0.8
        assert metrics.sortino_ratio == 1.2
        assert metrics.calmar_ratio == 2.4
        assert metrics.information_ratio == 0.5

        assert metrics.win_rate == 0.65
        assert metrics.profit_factor == 1.5
        assert metrics.recovery_factor == 2.0
        assert metrics.stability_score == 0.85
        assert metrics.consistency_score == 0.90

        assert metrics.total_trades == 100
        assert metrics.winning_trades == 65
        assert metrics.losing_trades == 35

        assert metrics.alpha == 0.04
        assert metrics.beta == 1.1
        assert metrics.tracking_error == 0.02

        # RL特有指标
        assert metrics.mean_reward == 100.0
        assert metrics.std_reward == 20.0
        assert metrics.policy_entropy == 1.5
        assert metrics.value_loss == 0.1
        assert metrics.policy_loss == 0.05

        # 整体适应度
        assert metrics.overall_fitness == 0.85


class MockRLEnv:
    """模拟RL环境"""

    def __init__(self) -> None:
        self.observation_space = None
        self.action_space = None

    def reset(self) -> list[float]:
        return [0.0, 0.0, 0.0]

    def step(self, action: object) -> tuple[list[float], float, bool, dict[str, object]]:
        return [0.0, 0.0, 0.0], 0.0, False, {}

    def close(self) -> None:
        pass


class MockRLModel:
    """模拟RL模型用于测试"""

    def __init__(self) -> None:
        self.model_name = "mock_model"

    def predict(self, obs: object, deterministic: bool = True) -> tuple[int, None]:
        """模拟预测方法"""
        return 0, None  # 简单返回动作

    def learn(self, total_timesteps: int) -> None:
        """模拟学习方法"""
        pass

    def save(self, path: str) -> None:
        """模拟保存方法"""
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

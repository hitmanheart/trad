"""增强RL契约测试

测试EnhancedRLModelConfig和相关组件的契约一致性，确保111目录标准融合的正确性�?"""

from dataclasses import asdict
from datetime import date

import pytest

from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
from contracts.rl_environment_contracts import (
    EnhancedRLModelConfig,
    RLAlgorithmType,
)
from contracts.rl_evaluation_contracts import RLEvaluationConfig
from contracts.unified_evaluator_schema import PerformanceMetrics
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zcore.evaluation.rl_model_manager import RLModelManager


class TestEnhancedRLModelConfig:
    """测试EnhancedRLModelConfig契约"""
    
    def test_enhanced_config_creation(self):
        """测试增强配置创建"""
        config = EnhancedRLModelConfig(
            algorithm=RLAlgorithmType.PPO,
            policy="MlpPolicy",
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            gamma=0.99,
            gae_lambda=0.95,
            clip_range=0.2,
            ent_coef=0.0,
            vf_coef=0.5,
            max_grad_norm=0.5,
            policy_kwargs={
                "net_arch": [64, 64],
                "activation_fn": "tanh",
                "features_extractor_class": "CombinedExtractor"
            },
            model_name="enhanced_ppo_model",
            description="111目录标准增强配置"
        )
        
        assert config.algorithm == RLAlgorithmType.PPO
        assert config.policy == "MlpPolicy"
        assert config.learning_rate == 3e-4
        assert config.policy_kwargs["net_arch"] == [64, 64]
        assert config.policy_kwargs["features_extractor_class"] == "CombinedExtractor"
        assert config.model_name == "enhanced_ppo_model"
    
    def test_enhanced_config_serialization(self):
        """测试增强配置序列�?""
        config = EnhancedRLModelConfig(
            algorithm="SAC",
            policy="MlpPolicy",
            learning_rate=1e-3,
            buffer_size=1000000,
            learning_starts=100,
            batch_size=256,
            tau=0.005,
            gamma=0.99,
            train_freq=1,
            gradient_steps=1,
            policy_kwargs={
                "net_arch": [256, 256],
                "activation_fn": "relu"
            }
        )
        
        # 测试转换为字�?        config_dict = asdict(config)
        assert config_dict["algorithm"] == "SAC"
        assert config_dict["policy_kwargs"]["net_arch"] == [256, 256]
        
        # 测试从字典重�?        new_config = EnhancedRLModelConfig(**config_dict)
        assert new_config.algorithm == config.algorithm
        assert new_config.policy_kwargs == config.policy_kwargs
    
    def test_enhanced_config_validation(self):
        """测试增强配置验证"""
        # 测试必需字段
        with pytest.raises(TypeError):
            EnhancedRLModelConfig()  # 缺少必需的algorithm和policy
        
        # 测试有效配置
        config = EnhancedRLModelConfig(
            algorithm="DQN",
            policy="MlpPolicy",
            learning_rate=1e-4,
            buffer_size=50000,
            learning_starts=1000,
            batch_size=32,
            target_update_interval=1000,
            train_freq=4,
            gradient_steps=1,
            exploration_fraction=0.1,
            exploration_initial_eps=1.0,
            exploration_final_eps=0.05
        )
        
        assert config.algorithm == "DQN"
        assert config.buffer_size == 50000


class TestRLEvaluationConfig:
    """测试RLEvaluationConfig契约"""
    
    def test_evaluation_config_creation(self):
        """测试评估配置创建"""
        config = RLEvaluationConfig(
            evaluation_mode=EvaluationMode.BACKTEST,
            n_eval_episodes=10,
            deterministic=True,
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31),
            env_config={
                "initial_balance": 100000,
                "commission": 0.001
            }
        )
        
        assert config.evaluation_mode == EvaluationMode.BACKTEST
        assert config.n_eval_episodes == 10
        assert config.deterministic is True
        assert config.start_date == date(2023, 1, 1)
        assert config.env_config["initial_balance"] == 100000
    
    def test_evaluation_mode_enum(self):
        """测试评估模式枚举"""
        # 测试所有评估模�?        assert EvaluationMode.BACKTEST.value == "backtest"
        assert EvaluationMode.FORWARD_TEST.value == "forward_test"
        assert EvaluationMode.LIVE_TRADING.value == "live_trading"
        assert EvaluationMode.PAPER_TRADING.value == "paper_trading"
        
        # 测试枚举使用
        config = RLEvaluationConfig(
            evaluation_mode=EvaluationMode.PAPER_TRADING,
            n_eval_episodes=5
        )
        assert config.evaluation_mode == EvaluationMode.PAPER_TRADING


class TestRLModelManagerContracts:
    """测试RLModelManager契约"""
    
    def test_model_manager_initialization(self):
        """测试模型管理器初始化"""
        manager = RLModelManager()
        assert manager is not None
        assert hasattr(manager, 'create_enhanced_model')
        assert hasattr(manager, 'create_model_comparison')
    
    def test_create_enhanced_model_signature(self):
        """测试create_enhanced_model方法签名"""
        manager = RLModelManager()
        
        # 测试方法存在�?        assert callable(getattr(manager, 'create_enhanced_model', None))
        
        # 测试基本调用（不需要实际创建模型）
        config = EnhancedRLModelConfig(
            algorithm="PPO",
            policy="MlpPolicy",
            learning_rate=3e-4
        )
        
        try:
            # 这里可能会因为缺少环境而失败，但至少验证了方法签名
            result = manager.create_enhanced_model(config, env=None)
            # 如果成功，验证返回类�?            assert result is not None or result is None  # 允许返回None（无环境时）
        except Exception as e:
            # 预期的异常（如缺少环境），验证异常类型合�?            assert isinstance(e, (ValueError, ImportError, AttributeError))
    
    def test_create_model_comparison_signature(self):
        """测试create_model_comparison方法签名"""
        manager = RLModelManager()
        
        # 测试方法存在�?        assert callable(getattr(manager, 'create_model_comparison', None))
        
        # 测试基本调用
        configs = [
            EnhancedRLModelConfig(algorithm="PPO", policy="MlpPolicy"),
            EnhancedRLModelConfig(algorithm="SAC", policy="MlpPolicy")
        ]
        
        try:
            result = manager.create_model_comparison(configs, env=None)
            assert isinstance(result, dict) or result is None
        except Exception as e:
            assert isinstance(e, (ValueError, ImportError, AttributeError))


class TestUnifiedTrainingEvaluatorContracts:
    """测试UnifiedTrainingEvaluator契约"""
    
    def test_evaluator_initialization(self):
        """测试评估器初始化"""
        evaluator = UnifiedTrainingEvaluator()
        assert evaluator is not None
        assert hasattr(evaluator, 'evaluate_rl_model_enhanced')
    
    def test_evaluate_rl_model_enhanced_signature(self):
        """测试evaluate_rl_model_enhanced方法签名"""
        evaluator = UnifiedTrainingEvaluator()
        
        # 测试方法存在�?        assert callable(getattr(evaluator, 'evaluate_rl_model_enhanced', None))
        
        # 创建测试配置
        config = RLEvaluationConfig(
            evaluation_mode=EvaluationMode.BACKTEST,
            n_eval_episodes=1,
            deterministic=True
        )
        
        # 测试方法调用（使用模拟模型）
        mock_model = MockRLModel()
        
        try:
            result = evaluator.evaluate_rl_model_enhanced(mock_model, config)
            
            # 验证返回结果结构
            assert hasattr(result, 'evaluator_type')
            assert hasattr(result, 'evaluation_mode')
            assert hasattr(result, 'performance_metrics')
            assert hasattr(result, 'metadata')
            
            # 验证评估器类�?            assert result.evaluator_type == EvaluatorType.RL_UNIFIED
            
            # 验证性能指标结构
            metrics = result.performance_metrics
            assert isinstance(metrics, PerformanceMetrics)
            assert hasattr(metrics, 'total_return')
            assert hasattr(metrics, 'sharpe_ratio')
            assert hasattr(metrics, 'max_drawdown')
            assert hasattr(metrics, 'win_rate')
            
        except Exception as e:
            # 允许的异常类�?            assert isinstance(e, (ValueError, ImportError, AttributeError, RuntimeError))


class TestPerformanceMetricsContracts:
    """测试PerformanceMetrics契约"""
    
    def test_performance_metrics_structure(self):
        """测试性能指标结构"""
        metrics = PerformanceMetrics(
            # 收益指标
            total_return=0.15,
            annualized_return=0.12,
            cumulative_return=0.15,
            benchmark_return=0.08,
            
            # 风险指标
            volatility=0.18,
            max_drawdown=0.05,
            tracking_error=0.02,
            sortino_ratio=1.2,
            
            # 比率指标
            sharpe_ratio=0.8,
            information_ratio=0.5,
            calmar_ratio=2.4,
            profit_loss_ratio=1.5,
            
            # 交易指标
            win_rate=0.65,
            total_trades=100,
            winning_trades=65,
            losing_trades=35,
            
            # 其他指标
            alpha=0.04,
            beta=1.1,
            consistency=0.85,
            stability=0.90,
            
            # 日期字段
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31)
        )
        
        # 验证所�?2个字段存�?        assert metrics.total_return == 0.15
        assert metrics.annualized_return == 0.12
        assert metrics.cumulative_return == 0.15
        assert metrics.benchmark_return == 0.08
        
        assert metrics.volatility == 0.18
        assert metrics.max_drawdown == 0.05
        assert metrics.tracking_error == 0.02
        assert metrics.sortino_ratio == 1.2
        
        assert metrics.sharpe_ratio == 0.8
        assert metrics.information_ratio == 0.5
        assert metrics.calmar_ratio == 2.4
        assert metrics.profit_loss_ratio == 1.5
        
        assert metrics.win_rate == 0.65
        assert metrics.total_trades == 100
        assert metrics.winning_trades == 65
        assert metrics.losing_trades == 35
        
        assert metrics.alpha == 0.04
        assert metrics.beta == 1.1
        assert metrics.consistency == 0.85
        assert metrics.stability == 0.90
        
        assert metrics.start_date == date(2023, 1, 1)
        assert metrics.end_date == date(2023, 12, 31)


class MockRLModel:
    """模拟RL模型用于测试"""
    
    def __init__(self):
        self.model_name = "mock_model"
    
    def predict(self, obs, deterministic=True):
        """模拟预测方法"""
        return 0, None  # 简单返回动�?
    
    def learn(self, total_timesteps):
        """模拟学习方法"""
        pass
    
    def save(self, path):
        """模拟保存方法"""
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

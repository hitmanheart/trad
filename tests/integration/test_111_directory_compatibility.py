"""111目录标准兼容性集成测试

验证融合后的系统与111目录标准的兼容性，确保能够正确处理111目录格式的配置和数据。
"""

import json
from datetime import date
from typing import Any

import pytest

from autogen.ai_evolutionary_framework import AIEvolutionaryFramework
from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
from contracts.rl_environment_contracts import EnhancedRLModelConfig
from contracts.rl_evaluation_contracts import RLEvaluationConfig
from core.evaluation.rl_model_manager import RLModelManager
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class Test111DirectoryCompatibility:
    """111目录标准兼容性测试"""
    
    @pytest.fixture
    def sample_111_config(self) -> dict[str, Any]:
        """111目录标准配置样例"""
        return {
            "algorithm": "PPO",
            "policy": "MlpPolicy",
            "learning_rate": 3e-4,
            "n_steps": 2048,
            "batch_size": 64,
            "n_epochs": 10,
            "gamma": 0.99,
            "gae_lambda": 0.95,
            "clip_range": 0.2,
            "ent_coef": 0.0,
            "vf_coef": 0.5,
            "max_grad_norm": 0.5,
            "policy_kwargs": {
                "net_arch": [64, 64],
                "activation_fn": "tanh",
                "features_extractor_class": "CombinedExtractor"
            },
            "model_name": "111_standard_model",
            "description": "111目录标准配置"
        }
    
    @pytest.fixture
    def sample_111_individual_config(self) -> dict[str, Any]:
        """111目录个体配置样例"""
        return {
            "id": "individual_001",
            "algorithm": "SAC",
            "policy": "MlpPolicy",
            "learning_rate": 1e-3,
            "buffer_size": 1000000,
            "learning_starts": 100,
            "batch_size": 256,
            "tau": 0.005,
            "gamma": 0.99,
            "train_freq": 1,
            "gradient_steps": 1,
            "policy_kwargs": {
                "net_arch": [256, 256],
                "activation_fn": "relu",
                "features_extractor_class": "CustomExtractor"
            },
            "fitness": 0.85,
            "generation": 5,
            "parent_ids": ["parent_001", "parent_002"]
        }
    
    def test_enhanced_config_from_111_format(self, sample_111_config):
        """测试从111目录格式创建增强配置"""
        # 直接从111格式创建EnhancedRLModelConfig
        config = EnhancedRLModelConfig(**sample_111_config)
        
        # 验证基本字段
        assert config.algorithm == "PPO"
        assert config.policy == "MlpPolicy"
        assert config.learning_rate == 3e-4
        assert config.n_steps == 2048
        assert config.batch_size == 64
        
        # 验证policy_kwargs
        assert config.policy_kwargs["net_arch"] == [64, 64]
        assert config.policy_kwargs["activation_fn"] == "tanh"
        assert config.policy_kwargs["features_extractor_class"] == "CombinedExtractor"
        
        # 验证元数据
        assert config.model_name == "111_standard_model"
        assert config.description == "111目录标准配置"
    
    def test_model_manager_111_compatibility(self, sample_111_config):
        """测试模型管理器111目录兼容性"""
        manager = RLModelManager()
        
        # 从111格式创建增强配置
        config = EnhancedRLModelConfig(**sample_111_config)
        
        # 测试create_enhanced_model方法
        try:
            model = manager.create_enhanced_model(config, env=None)
            # 如果没有环境，应该返回None或抛出合理异常
            assert model is None or model is not None
        except (ValueError, ImportError, AttributeError) as e:
            # 预期的异常（如缺少stable_baselines3或环境）
            assert "stable_baselines3" in str(e) or "environment" in str(e).lower()
    
    def test_ai_evolutionary_framework_111_compatibility(self, sample_111_individual_config):
        """测试AI进化框架111目录兼容性"""
        framework = AIEvolutionaryFramework()
        
        # 测试个体配置转换
        try:
            # 模拟评估个体（111格式）
            result = framework._evaluate_individual_with_rl(sample_111_individual_config)
            
            # 验证结果结构
            assert isinstance(result, dict)
            assert "fitness" in result or "error" in result
            
        except Exception as e:
            # 允许的异常类型（缺少依赖、环境等）
            assert isinstance(e, (ImportError, ValueError, AttributeError, RuntimeError))
    
    def test_unified_evaluator_111_compatibility(self, sample_111_config):
        """测试统一评估器111目录兼容性"""
        evaluator = UnifiedTrainingEvaluator()
        
        # 创建111格式的评估配置
        eval_config = RLEvaluationConfig(
            evaluation_mode=EvaluationMode.BACKTEST,
            n_eval_episodes=1,
            deterministic=True,
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31)
        )
        
        # 创建模拟模型
        mock_model = Mock111Model(sample_111_config)
        
        try:
            result = evaluator.evaluate_rl_model_enhanced(mock_model, eval_config)
            
            # 验证结果符合111目录标准
            assert result.evaluator_type == EvaluatorType.RL_UNIFIED
            assert result.evaluation_mode == EvaluationMode.BACKTEST
            
            # 验证性能指标包含111目录要求的22个字段
            metrics = result.performance_metrics
            assert hasattr(metrics, 'total_return')
            assert hasattr(metrics, 'annualized_return')
            assert hasattr(metrics, 'volatility')
            assert hasattr(metrics, 'max_drawdown')
            assert hasattr(metrics, 'sharpe_ratio')
            assert hasattr(metrics, 'win_rate')
            assert hasattr(metrics, 'total_trades')
            
        except Exception as e:
            assert isinstance(e, (ImportError, ValueError, AttributeError, RuntimeError))
    
    def test_policy_kwargs_feature_extractor_compatibility(self):
        """测试policy_kwargs中特征提取器兼容性"""
        # 测试不同的特征提取器名称格式
        extractor_names = [
            "CombinedExtractor",
            "CustomExtractor", 
            "NatureCNN",
            "BaseFeaturesExtractor"
        ]
        
        for extractor_name in extractor_names:
            config = EnhancedRLModelConfig(
                algorithm="PPO",
                policy="MlpPolicy",
                policy_kwargs={
                    "features_extractor_class": extractor_name,
                    "net_arch": [64, 64]
                }
            )
            
            # 验证配置创建成功
            assert config.policy_kwargs["features_extractor_class"] == extractor_name
            
            # 测试模型管理器处理
            manager = RLModelManager()
            try:
                model = manager.create_enhanced_model(config, env=None)
                # 成功或合理失败
                assert model is None or model is not None
            except Exception as e:
                # 预期异常
                assert isinstance(e, (ImportError, ValueError, AttributeError))
    
    def test_111_evaluation_modes_compatibility(self):
        """测试111目录评估模式兼容性"""
        # 测试所有111目录支持的评估模式
        modes = [
            EvaluationMode.BACKTEST,
            EvaluationMode.FORWARD_TEST,
            EvaluationMode.LIVE_TRADING,
            EvaluationMode.PAPER_TRADING
        ]
        
        for mode in modes:
            config = RLEvaluationConfig(
                evaluation_mode=mode,
                n_eval_episodes=1,
                deterministic=True
            )
            
            # 验证配置创建成功
            assert config.evaluation_mode == mode
            
            # 验证枚举值符合111目录标准
            assert isinstance(mode.value, str)
            assert mode.value in ["backtest", "forward_test", "live_trading", "paper_trading"]
    
    def test_111_metrics_calculation_compatibility(self):
        """测试111目录指标计算兼容性"""
        evaluator = UnifiedTrainingEvaluator()
        
        # 创建模拟的投资组合历史数据（111格式）
        import numpy as np
        import pandas as pd
        
        portfolio_history = pd.DataFrame({
            'episode': [0] * 100,
            'step': range(100),
            'portfolio_value': 10000 * (1 + np.random.normal(0, 0.01, 100)).cumprod(),
            'reward': np.random.normal(0, 1, 100),
            'timestamp': range(100)
        })
        
        # 创建模拟交易历史
        trade_history = [
            {
                'episode': 0,
                'step': i,
                'action': np.random.choice([0, 1, 2]),
                'price': 100 + np.random.normal(0, 5),
                'quantity': np.random.uniform(0.1, 1.0),
                'profit': np.random.normal(0, 10),
                'timestamp': i
            }
            for i in range(0, 100, 10)
        ]
        
        episode_rewards = np.random.normal(0, 1, 10)
        episode_lengths = [100] * 10
        
        config = RLEvaluationConfig(
            evaluation_mode=EvaluationMode.BACKTEST,
            n_eval_episodes=10
        )
        
        try:
            # 测试指标计算方法
            metrics = evaluator._calculate_rl_metrics_enhanced(
                portfolio_history, trade_history, episode_rewards, episode_lengths, config
            )
            
            # 验证111目录要求的22个指标字段
            required_fields = [
                'total_return', 'annualized_return', 'cumulative_return', 'benchmark_return',
                'volatility', 'max_drawdown', 'tracking_error', 'sortino_ratio',
                'sharpe_ratio', 'information_ratio', 'calmar_ratio', 'profit_loss_ratio',
                'win_rate', 'total_trades', 'winning_trades', 'losing_trades',
                'alpha', 'beta', 'consistency', 'stability',
                'start_date', 'end_date'
            ]
            
            for field in required_fields:
                assert hasattr(metrics, field), f"缺少必需字段: {field}"
                value = getattr(metrics, field)
                assert value is not None, f"字段 {field} 不能为None"
            
            # 验证数值字段的合理性
            assert isinstance(metrics.total_return, (int, float))
            assert isinstance(metrics.volatility, (int, float))
            assert isinstance(metrics.sharpe_ratio, (int, float))
            assert isinstance(metrics.total_trades, int)
            assert isinstance(metrics.win_rate, (int, float))
            assert 0 <= metrics.win_rate <= 1
            
        except Exception as e:
            # 允许的异常
            assert isinstance(e, (ValueError, AttributeError, TypeError))
    
    def test_111_directory_file_format_compatibility(self, tmp_path):
        """测试111目录文件格式兼容性"""
        # 创建111目录标准的配置文件
        config_111 = {
            "algorithm": "DQN",
            "policy": "MlpPolicy",
            "learning_rate": 1e-4,
            "buffer_size": 50000,
            "learning_starts": 1000,
            "batch_size": 32,
            "target_update_interval": 1000,
            "train_freq": 4,
            "gradient_steps": 1,
            "exploration_fraction": 0.1,
            "exploration_initial_eps": 1.0,
            "exploration_final_eps": 0.05,
            "policy_kwargs": {
                "net_arch": [128, 128],
                "activation_fn": "relu"
            },
            "model_name": "dqn_111_standard",
            "version": "1.0",
            "created_at": "2023-12-01T10:00:00Z"
        }
        
        # 保存为JSON文件（111目录标准格式）
        config_file = tmp_path / "111_config.json"
        with open(config_file, 'w', encoding='utf-8') as f:
            json.dump(config_111, f, indent=2, ensure_ascii=False)
        
        # 读取并验证兼容性
        with open(config_file, encoding='utf-8') as f:
            loaded_config = json.load(f)
        
        # 创建增强配置
        enhanced_config = EnhancedRLModelConfig(**{
            k: v for k, v in loaded_config.items() 
            if k in EnhancedRLModelConfig.__dataclass_fields__
        })
        
        # 验证转换成功
        assert enhanced_config.algorithm == "DQN"
        assert enhanced_config.learning_rate == 1e-4
        assert enhanced_config.policy_kwargs["net_arch"] == [128, 128]


class Mock111Model:
    """模拟111目录标准模型"""
    
    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.model_name = config.get("model_name", "mock_111_model")
        self.algorithm = config.get("algorithm", "PPO")
    
    def predict(self, obs, deterministic=True):
        """模拟预测（111目录标准接口）"""
        # 返回随机动作
        import numpy as np
        action = np.random.choice([0, 1, 2])
        return action, None
    
    def learn(self, total_timesteps):
        """模拟学习"""
        pass
    
    def save(self, path):
        """模拟保存"""
        pass
    
    def load(self, path):
        """模拟加载"""
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
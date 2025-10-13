"""
AI进化框架与RL评估系统集成测试

验证AI进化框架与RL评估系统的协同工作，特别�?11目录标准融合后的完整流程�?
测试覆盖�?1. 个体配置解析与模型构�?2. RL模型评估流程
3. 性能指标计算与返�?4. 111目录标准兼容�?5. 向后兼容性验�?6. 错误处理和降级机�?"""


import pytest

from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
from contracts.rl_evaluation_contracts import EnhancedIndividualConfig, RLEvaluationConfig
from contracts.unified_evaluator_schema import PerformanceMetrics


class TestEnhancedIndividualConfigIntegration:
    """增强个体配置集成测试"""

    @pytest.fixture
    def enhanced_individual_111_standard(self):
        """111目录标准个体配置"""
        return {
            "model_type": "PPO",
            "learning_rate": 3e-4,
            "batch_size": 128,
            "policy_kwargs": {
                "net_arch": [256, 256],
                "activation_fn": "relu"
            },
            "algorithm_kwargs": {
                "gamma": 0.99,
                "gae_lambda": 0.95,
                "clip_range": 0.2,
                "n_steps": 2048,
                "n_epochs": 10
            },
            "network_arch": {
                "hidden_sizes": [256, 256],
                "activation": "relu",
                "dropout_rate": 0.1
            }
        }

    @pytest.fixture
    def legacy_individual(self):
        """传统格式个体配置（向后兼容）"""
        return {
            "model_type": "A2C",
            "hyperparams": {
                "learning_rate": 7e-4,
                "batch_size": 64,
                "gamma": 0.98
            },
            "policy_kwargs": {
                "net_arch": [128, 128]
            }
        }

    def test_enhanced_individual_config_parsing(self, enhanced_individual_111_standard):
        """测试增强个体配置解析�?11目录标准�?""
        # 测试配置解析
        enhanced_config = EnhancedIndividualConfig.from_dict(enhanced_individual_111_standard)
        
        # 验证基础参数
        assert enhanced_config.model_type == "PPO"
        assert enhanced_config.learning_rate == 3e-4
        assert enhanced_config.batch_size == 128
        
        # 验证111目录标准参数
        assert enhanced_config.policy_kwargs["net_arch"] == [256, 256]
        assert enhanced_config.policy_kwargs["activation_fn"] == "relu"
        assert enhanced_config.algorithm_kwargs["gamma"] == 0.99
        assert enhanced_config.algorithm_kwargs["gae_lambda"] == 0.95
        assert enhanced_config.network_arch["hidden_sizes"] == [256, 256]
        assert enhanced_config.network_arch["activation"] == "relu"

    def test_parameter_validation(self):
        """测试参数验证"""
        # 测试无效学习�?        with pytest.raises(ValueError):
            EnhancedIndividualConfig(learning_rate=-1.0)
        
        # 测试无效批次大小
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(batch_size=0)
        
        # 测试无效模型类型
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(model_type="INVALID_MODEL")

    def test_serialization_integration(self, enhanced_individual_111_standard):
        """测试序列化集�?""
        # 创建配置
        config = EnhancedIndividualConfig.from_dict(enhanced_individual_111_standard)
        
        # 序列�?        serialized = config.to_dict()
        
        # 反序列化
        restored = EnhancedIndividualConfig.from_dict(serialized)
        
        # 验证往返一致�?        assert restored.model_type == config.model_type
        assert restored.learning_rate == config.learning_rate
        assert restored.batch_size == config.batch_size
        assert restored.policy_kwargs == config.policy_kwargs
        assert restored.algorithm_kwargs == config.algorithm_kwargs
        assert restored.network_arch == config.network_arch

    def test_hyperparams_migration(self):
        """测试hyperparams迁移逻辑"""
        legacy_config = {
            "model_type": "PPO",
            "hyperparams": {
                "gamma": 0.98,
                "gae_lambda": 0.9,
                "net_arch": [128, 64],
                "activation": "sigmoid",
                "hidden_sizes": [128, 64]
            }
        }
        
        config = EnhancedIndividualConfig.from_dict(legacy_config)
        
        # 验证参数正确迁移到对应字�?        assert config.algorithm_kwargs["gamma"] == 0.98
        assert config.algorithm_kwargs["gae_lambda"] == 0.9
        assert config.policy_kwargs["net_arch"] == [128, 64]
        assert config.network_arch["activation"] == "sigmoid"
        assert config.network_arch["hidden_sizes"] == [128, 64]

    def test_backward_compatibility_config(self, legacy_individual):
        """测试向后兼容性配�?""
        config = EnhancedIndividualConfig.from_dict(legacy_individual)
        
        # 验证基础参数
        assert config.model_type == "A2C"
        assert config.learning_rate == 7e-4
        assert config.batch_size == 64
        
        # 验证迁移的参�?        assert config.algorithm_kwargs["gamma"] == 0.98
        assert config.policy_kwargs["net_arch"] == [128, 128]


class TestRLEvaluationConfigIntegration:
    """RL评估配置集成测试"""

    @pytest.fixture
    def rl_evaluation_config(self):
        """RL评估配置"""
        return RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="BTCUSDT",
            start_date="2023-01-01",
            end_date="2023-12-31",
            n_eval_episodes=20,
            deterministic=True,
            return_episode_rewards=True
        )

    def test_rl_evaluation_config_integration(self, rl_evaluation_config):
        """测试RL评估配置集成"""
        # 验证配置正确�?        assert rl_evaluation_config.evaluator_type == EvaluatorType.RL_UNIFIED
        assert rl_evaluation_config.evaluation_mode == EvaluationMode.TESTING
        assert rl_evaluation_config.n_eval_episodes == 20
        assert rl_evaluation_config.deterministic is True

    def test_performance_metrics_40_fields_compatibility(self):
        """测试40字段性能指标兼容�?""
        metrics = PerformanceMetrics()
        
        # 验证40字段存在（基于之前的调研结果�?        expected_fields = [
            'total_return', 'annualized_return', 'cumulative_return',
            'volatility', 'max_drawdown', 'var_95', 'cvar_95',
            'sharpe_ratio', 'sortino_ratio', 'calmar_ratio',
        ]
        
        for field in expected_fields[:10]:  # 测试�?0个字�?            assert hasattr(metrics, field), f"缺少字段: {field}"


class TestContractIntegration:
    """契约集成测试"""

    def test_contract_field_consistency(self):
        """测试契约字段一致�?""
        # 创建默认配置
        config = EnhancedIndividualConfig()
        
        # 验证必需字段存在
        assert hasattr(config, 'model_type')
        assert hasattr(config, 'learning_rate')
        assert hasattr(config, 'batch_size')
        assert hasattr(config, 'policy_kwargs')
        assert hasattr(config, 'algorithm_kwargs')
        assert hasattr(config, 'network_arch')
        assert hasattr(config, 'hyperparams')

    def test_contract_type_annotations(self):
        """测试契约类型注解"""
        # 验证EnhancedIndividualConfig有正确的类型注解
        annotations = EnhancedIndividualConfig.__annotations__
        
        assert 'model_type' in annotations
        assert 'learning_rate' in annotations
        assert 'batch_size' in annotations
        assert 'policy_kwargs' in annotations
        assert 'algorithm_kwargs' in annotations
        assert 'network_arch' in annotations

    def test_contract_default_values(self):
        """测试契约默认�?""
        config = EnhancedIndividualConfig()
        
        # 验证默认�?        assert config.model_type == "PPO"
        assert config.learning_rate == 3e-4
        assert config.batch_size == 64
        assert isinstance(config.policy_kwargs, dict)
        assert isinstance(config.algorithm_kwargs, dict)
        assert isinstance(config.network_arch, dict)

    def test_error_handling_integration(self):
        """测试错误处理集成"""
        # 测试各种错误情况
        error_cases = [
            {"model_type": "INVALID_MODEL"},  # 无效模型类型
            {"learning_rate": -1.0},  # 无效学习�?            {"batch_size": 0},  # 无效批次大小
        ]
        
        for error_case in error_cases:
            with pytest.raises(ValueError):
                EnhancedIndividualConfig.from_dict(error_case)

    def test_111_standard_compatibility(self):
        """测试111目录标准兼容�?""
        # 111目录标准配置
        config_111 = {
            "model_type": "SAC",
            "learning_rate": 1e-3,
            "batch_size": 256,
            "policy_kwargs": {"net_arch": [400, 300]},
            "algorithm_kwargs": {"gamma": 0.95, "tau": 0.01},
            "network_arch": {"hidden_sizes": [400, 300], "activation": "sigmoid"}
        }
        
        # 创建配置
        config = EnhancedIndividualConfig.from_dict(config_111)
        
        # 验证111标准参数正确解析
        assert config.model_type == "SAC"
        assert config.learning_rate == 1e-3
        assert config.batch_size == 256
        assert config.policy_kwargs["net_arch"] == [400, 300]
        assert config.algorithm_kwargs["gamma"] == 0.95
        assert config.algorithm_kwargs["tau"] == 0.01
        assert config.network_arch["hidden_sizes"] == [400, 300]
        assert config.network_arch["activation"] == "sigmoid"

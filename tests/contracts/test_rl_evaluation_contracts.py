"""
RL评估契约测试

验证rl_evaluation_contracts.py中定义的数据类的完整性、一致性和契约遵守情况。
特别关注111目录标准融合后的EnhancedIndividualConfig契约。

测试覆盖：
1. EnhancedIndividualConfig字段完整性
2. 类型注解正确性
3. 默认值合理性
4. 序列化/反序列化
5. 111目录标准兼容性
6. 向后兼容性验证
"""


import pytest

from contracts.evaluation_contracts import EvaluationConfig
from contracts.rl_evaluation_contracts import (
    EnhancedIndividualConfig,
    RLEvaluationConfig,
)


class TestEnhancedIndividualConfig:
    """增强个体配置测试（111目录标准融合）"""

    def test_default_initialization(self):
        """测试默认初始化"""
        config = EnhancedIndividualConfig()

        # 基础参数
        assert config.model_type == "PPO"
        assert config.learning_rate == 3e-4
        assert config.batch_size == 64
        
        # 111目录标准参数 - 验证默认值结构
        assert isinstance(config.policy_kwargs, dict)
        assert isinstance(config.algorithm_kwargs, dict)
        assert isinstance(config.network_arch, dict)
        assert isinstance(config.hyperparams, dict)
        
        # 验证默认值内容
        assert config.policy_kwargs["net_arch"] == [64, 64]
        assert config.policy_kwargs["activation_fn"] == "tanh"
        assert config.algorithm_kwargs["gamma"] == 0.99
        assert config.algorithm_kwargs["gae_lambda"] == 0.95
        assert config.network_arch["hidden_sizes"] == [64, 64]
        assert config.network_arch["activation"] == "tanh"

    def test_custom_initialization(self):
        """测试自定义初始化"""
        config = EnhancedIndividualConfig(
            model_type="SAC",
            learning_rate=1e-3,
            batch_size=128,
            policy_kwargs={"net_arch": [256, 256]},
            algorithm_kwargs={"gamma": 0.99, "tau": 0.005},
            network_arch={"hidden_sizes": [256, 256], "activation": "relu"},
            hyperparams={"buffer_size": 100000}
        )

        assert config.model_type == "SAC"
        assert config.learning_rate == 1e-3
        assert config.batch_size == 128
        assert config.policy_kwargs == {"net_arch": [256, 256]}
        assert config.algorithm_kwargs == {"gamma": 0.99, "tau": 0.005}
        assert config.network_arch == {"hidden_sizes": [256, 256], "activation": "relu"}
        assert config.hyperparams == {"buffer_size": 100000}

    def test_field_types(self):
        """测试字段类型"""
        config = EnhancedIndividualConfig()

        # 基础类型
        assert isinstance(config.model_type, str)
        assert isinstance(config.learning_rate, float)
        assert isinstance(config.batch_size, int)
        
        # 字典类型
        assert isinstance(config.policy_kwargs, dict)
        assert isinstance(config.algorithm_kwargs, dict)
        assert isinstance(config.network_arch, dict)
        assert isinstance(config.hyperparams, dict)

    def test_post_init_validation(self):
        """测试后初始化验证"""
        # 正常情况
        config = EnhancedIndividualConfig(learning_rate=1e-3, batch_size=32)
        assert config.learning_rate == 1e-3
        assert config.batch_size == 32

        # 边界值测试
        config_min = EnhancedIndividualConfig(learning_rate=1e-6, batch_size=1)
        assert config_min.learning_rate == 1e-6
        assert config_min.batch_size == 1

        # 无效值应该被处理（根据实际验证逻辑）
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(learning_rate=-1.0)
        
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(batch_size=0)

    def test_to_dict_conversion(self):
        """测试转换为字典"""
        config = EnhancedIndividualConfig(
            model_type="TD3",
            learning_rate=5e-4,
            policy_kwargs={"net_arch": [400, 300]},
            algorithm_kwargs={"gamma": 0.95}
        )

        config_dict = config.to_dict()

        assert isinstance(config_dict, dict)
        assert config_dict["model_type"] == "TD3"
        assert config_dict["learning_rate"] == 5e-4
        assert config_dict["policy_kwargs"] == {"net_arch": [400, 300]}
        assert config_dict["algorithm_kwargs"] == {"gamma": 0.95}

    def test_from_dict_conversion(self):
        """测试从字典创建"""
        config_dict = {
            "model_type": "A2C",
            "learning_rate": 7e-4,
            "batch_size": 256,
            "policy_kwargs": {"net_arch": [128, 128]},
            "algorithm_kwargs": {"n_steps": 5, "gamma": 0.99},
            "network_arch": {"hidden_sizes": [128, 128], "activation": "tanh"},
            "hyperparams": {"ent_coef": 0.01}
        }

        config = EnhancedIndividualConfig.from_dict(config_dict)

        assert config.model_type == "A2C"
        assert config.learning_rate == 7e-4
        assert config.batch_size == 256
        
        # 验证字典参数正确合并
        assert config.policy_kwargs["net_arch"] == [128, 128]
        assert config.algorithm_kwargs["n_steps"] == 5
        assert config.algorithm_kwargs["gamma"] == 0.99
        assert config.network_arch["hidden_sizes"] == [128, 128]
        assert config.network_arch["activation"] == "tanh"
        assert config.hyperparams == {"ent_coef": 0.01}

    def test_backward_compatibility(self):
        """测试向后兼容性"""
        # 原始格式（项目现有格式）
        legacy_dict = {
            "model_type": "PPO",
            "hyperparams": {"learning_rate": 3e-4, "batch_size": 64},
            "policy_kwargs": {"net_arch": [64, 64]}
        }

        config = EnhancedIndividualConfig.from_dict(legacy_dict)

        # 应该能正确解析
        assert config.model_type == "PPO"
        assert config.hyperparams == {"learning_rate": 3e-4, "batch_size": 64}
        assert config.policy_kwargs == {"net_arch": [64, 64]}

    def test_111_directory_standard_compatibility(self):
        """测试111目录标准兼容性"""
        # 111目录标准格式
        dir_111_dict = {
            "model_type": "SAC",
            "learning_rate": 1e-3,
            "batch_size": 128,
            "policy_kwargs": {
                "net_arch": [256, 256],
                "activation_fn": "relu"
            },
            "algorithm_kwargs": {
                "gamma": 0.99,
                "tau": 0.005,
                "buffer_size": 100000,
                "learning_starts": 1000
            },
            "network_arch": {
                "hidden_sizes": [256, 256],
                "activation": "relu",
                "dropout": 0.1
            }
        }

        config = EnhancedIndividualConfig.from_dict(dir_111_dict)

        # 验证111目录标准参数正确解析
        assert config.model_type == "SAC"
        assert config.learning_rate == 1e-3
        assert config.batch_size == 128
        assert config.policy_kwargs["net_arch"] == [256, 256]
        assert config.policy_kwargs["activation_fn"] == "relu"
        assert config.algorithm_kwargs["gamma"] == 0.99
        assert config.algorithm_kwargs["tau"] == 0.005
        assert config.network_arch["hidden_sizes"] == [256, 256]
        assert config.network_arch["activation"] == "relu"

    def test_serialization_roundtrip(self):
        """测试序列化往返"""
        original_config = EnhancedIndividualConfig(
            model_type="DDPG",
            learning_rate=2e-4,
            batch_size=100,
            policy_kwargs={"net_arch": [400, 300, 200]},
            algorithm_kwargs={"gamma": 0.98, "tau": 0.01},
            network_arch={"hidden_sizes": [400, 300, 200], "activation": "sigmoid"}
        )

        # 转换为字典再转回来
        config_dict = original_config.to_dict()
        restored_config = EnhancedIndividualConfig.from_dict(config_dict)

        # 验证所有字段一致
        assert restored_config.model_type == original_config.model_type
        assert restored_config.learning_rate == original_config.learning_rate
        assert restored_config.batch_size == original_config.batch_size
        assert restored_config.policy_kwargs == original_config.policy_kwargs
        assert restored_config.algorithm_kwargs == original_config.algorithm_kwargs
        assert restored_config.network_arch == original_config.network_arch


class TestRLEvaluationConfig:
    """RL评估配置测试"""

    def test_inheritance(self):
        """测试继承关系"""
        from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
        
        config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="BTCUSDT",
            start_date="2023-01-01",
            end_date="2023-12-31"
        )
        assert isinstance(config, EvaluationConfig)

    def test_default_values(self):
        """测试默认值"""
        from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
        
        config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="BTCUSDT",
            start_date="2023-01-01",
            end_date="2023-12-31"
        )

        # RL特定参数
        assert config.n_eval_episodes == 10
        assert config.deterministic is True
        assert config.render is False
        assert config.callback is None
        assert config.reward_threshold is None
        assert config.return_episode_rewards is True

    def test_custom_initialization(self):
        """测试自定义初始化"""
        from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
        
        config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="BTCUSDT",
            start_date="2023-01-01",
            end_date="2023-12-31",
            n_eval_episodes=50,
            deterministic=False,
            render=True,
            reward_threshold=100.0,
            return_episode_rewards=True
        )

        assert config.n_eval_episodes == 50
        assert config.deterministic is False
        assert config.render is True
        assert config.reward_threshold == 100.0
        assert config.return_episode_rewards is True


class TestContractIntegration:
    """契约集成测试"""

    def test_enhanced_config_in_evaluation_context(self):
        """测试增强配置在评估上下文中的使用"""
        from contracts.evaluation_contracts import EvaluationMode, EvaluatorType
        
        # 创建RL评估配置
        eval_config = RLEvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="BTCUSDT",
            start_date="2023-01-01",
            end_date="2023-12-31",
            n_eval_episodes=20,
            deterministic=True
        )

        # 创建增强个体配置
        individual_config = EnhancedIndividualConfig(
            model_type="PPO",
            learning_rate=3e-4,
            policy_kwargs={"net_arch": [128, 128]},
            algorithm_kwargs={"n_steps": 2048, "gamma": 0.99}
        )

        # 验证两个配置可以协同工作
        assert eval_config.n_eval_episodes == 20
        assert individual_config.model_type == "PPO"
        
        # 验证配置转换
        individual_dict = individual_config.to_dict()
        assert "model_type" in individual_dict
        assert "policy_kwargs" in individual_dict
        assert "algorithm_kwargs" in individual_dict

    def test_contract_consistency(self):
        """测试契约一致性"""
        # 验证EnhancedIndividualConfig包含所有必要字段
        config = EnhancedIndividualConfig()
        
        required_fields = [
            "model_type", "learning_rate", "batch_size",
            "policy_kwargs", "algorithm_kwargs", "network_arch", "hyperparams"
        ]
        
        for field in required_fields:
            assert hasattr(config, field), f"缺少必要字段: {field}"

    def test_field_completeness(self):
        """测试字段完整性（111目录标准）"""
        config = EnhancedIndividualConfig()
        
        # 验证所有111目录标准字段存在
        assert hasattr(config, 'model_type')
        assert hasattr(config, 'learning_rate')
        assert hasattr(config, 'batch_size')
        assert hasattr(config, 'policy_kwargs')
        assert hasattr(config, 'algorithm_kwargs')
        assert hasattr(config, 'network_arch')
        assert hasattr(config, 'hyperparams')
        
        # 验证方法存在
        assert hasattr(config, 'to_dict')
        assert hasattr(config, 'from_dict')
        assert hasattr(config, '__post_init__')
"""
训练契约测试 - 确保接口签名和字段完整�?
验证训练契约的结构完整性、类型安全性和向后兼容性�?确保所有契约字段、验证规则和转换逻辑的正确性�?
测试覆盖�?1. 契约结构完整性测�?2. 参数验证规则测试
3. 枚举值有效性测�?4. 字段约束测试
5. 向后兼容性测�?"""

from datetime import datetime

import pytest
from pydantic import ValidationError

from contracts.training_contracts import (
    EvaluationMetrics,
    ParameterMigrationInfo,
    TrainingAlgorithm,
    TrainingConfig,
    TrainingMode,
    TrainingResult,
)


class TestTrainingContractsStructure:
    """训练契约结构测试"""
    
    def test_training_algorithm_enum_completeness(self):
        """测试训练算法枚举的完整�?""
        expected_algorithms = {'ppo', 'sac', 'dqn', 'supervised', 'hybrid'}
        actual_algorithms = {algo.value for algo in TrainingAlgorithm}
        
        assert actual_algorithms == expected_algorithms, (
            f"算法枚举不完�? 期望 {expected_algorithms}, 实际 {actual_algorithms}"
        )
    
    def test_training_mode_enum_completeness(self):
        """测试训练模式枚举的完整�?""
        expected_modes = {
            'reinforcement_learning', 'supervised_learning', 
            'hybrid_learning', 'transfer_learning'
        }
        actual_modes = {mode.value for mode in TrainingMode}
        
        assert actual_modes == expected_modes, (
            f"训练模式枚举不完�? 期望 {expected_modes}, 实际 {actual_modes}"
        )
    
    def test_training_config_required_fields(self):
        """测试TrainingConfig必需字段"""
        # 最小有效配�?        config = TrainingConfig(algorithm=TrainingAlgorithm.PPO)
        
        # 验证必需字段存在
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.training_mode == TrainingMode.REINFORCEMENT_LEARNING  # 默认�?        assert config.epochs == 100  # 默认�?        assert config.batch_size == 32  # 默认�?        assert config.learning_rate == 0.001  # 默认�?        assert config.trace_id is not None
        assert isinstance(config.created_at, datetime)
    
    def test_training_config_field_constraints(self):
        """测试TrainingConfig字段约束"""
        # 测试epochs约束
        with pytest.raises(ValidationError) as exc_info:
            TrainingConfig(algorithm=TrainingAlgorithm.PPO, epochs=0)
        assert "Input should be greater than or equal to 1" in str(exc_info.value)
        
        with pytest.raises(ValidationError) as exc_info:
            TrainingConfig(algorithm=TrainingAlgorithm.PPO, learning_rate=0)
        assert "Input should be greater than 0" in str(exc_info.value)
        
        with pytest.raises(ValidationError) as exc_info:
            TrainingConfig(algorithm=TrainingAlgorithm.PPO, learning_rate=2.0)
        assert "Input should be less than or equal to 1" in str(exc_info.value)
    
    def test_training_result_required_fields(self):
        """测试TrainingResult必需字段"""
        result = TrainingResult(success=True)
        
        # 验证必需字段
        assert result.success is True
        assert result.metrics == {}  # 默认空字�?        assert result.history == {}  # 默认空字�?        assert result.metadata == {}  # 默认空字�?        assert result.training_time == 0.0  # 默认�?        assert result.trace_id is not None
        assert isinstance(result.completed_at, datetime)
    
    def test_evaluation_metrics_field_constraints(self):
        """测试EvaluationMetrics字段约束"""
        # 测试accuracy约束
        with pytest.raises(ValidationError) as exc_info:
            EvaluationMetrics(accuracy=-0.1)
        assert "Input should be greater than or equal to 0" in str(exc_info.value)
        
        with pytest.raises(ValidationError) as exc_info:
            EvaluationMetrics(accuracy=1.1)
        assert "Input should be less than or equal to 1" in str(exc_info.value)
        
        # 测试std_reward约束
        with pytest.raises(ValidationError) as exc_info:
            EvaluationMetrics(std_reward=-1.0)
        assert "Input should be greater than or equal to 0" in str(exc_info.value)


class TestTrainingConfigValidation:
    """训练配置验证测试"""
    
    def test_rl_params_auto_generation_ppo(self):
        """测试PPO算法的RL参数自动生成"""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING
        )
        
        # 验证PPO默认参数
        assert config.rl_params is not None
        expected_keys = {
            'n_steps', 'gamma', 'gae_lambda', 'clip_range',
            'ent_coef', 'vf_coef', 'max_grad_norm'
        }
        assert set(config.rl_params.keys()) == expected_keys
        
        # 验证具体�?        assert config.rl_params['n_steps'] == 2048
        assert config.rl_params['gamma'] == 0.99
        assert config.rl_params['clip_range'] == 0.2
    
    def test_rl_params_auto_generation_sac(self):
        """测试SAC算法的RL参数自动生成"""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SAC,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING
        )
        
        # 验证SAC默认参数
        assert config.rl_params is not None
        expected_keys = {
            'buffer_size', 'learning_starts', 'batch_size', 'tau',
            'gamma', 'train_freq', 'gradient_steps'
        }
        assert set(config.rl_params.keys()) == expected_keys
        
        # 验证具体�?        assert config.rl_params['buffer_size'] == 1000000
        assert config.rl_params['tau'] == 0.005
        assert config.rl_params['train_freq'] == 1
    
    def test_sl_params_auto_generation(self):
        """测试监督学习参数自动生成"""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SUPERVISED,
            training_mode=TrainingMode.SUPERVISED_LEARNING
        )
        
        # 验证监督学习默认参数
        assert config.sl_params is not None
        expected_keys = {
            'optimizer', 'loss_function', 'early_stopping',
            'patience', 'min_delta', 'monitor'
        }
        assert set(config.sl_params.keys()) == expected_keys
        
        # 验证具体�?        assert config.sl_params['optimizer'] == 'adam'
        assert config.sl_params['loss_function'] == 'mse'
        assert config.sl_params['early_stopping'] is True
    
    def test_custom_params_override_defaults(self):
        """测试自定义参数覆盖默认�?""
        custom_rl_params = {
            'n_steps': 1024,
            'gamma': 0.95,
            'clip_range': 0.1
        }
        
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING,
            rl_params=custom_rl_params
        )
        
        # 验证自定义参数生�?        assert config.rl_params == custom_rl_params
        assert config.rl_params['n_steps'] == 1024
        assert config.rl_params['gamma'] == 0.95


class TestParameterMigrationInfo:
    """参数迁移信息测试"""
    
    def test_migration_info_structure(self):
        """测试迁移信息结构完整�?""
        migration_info = ParameterMigrationInfo(
            source_format="legacy_dict",
            target_format="TrainingConfig"
        )
        
        # 验证必需字段
        assert migration_info.source_format == "legacy_dict"
        assert migration_info.target_format == "TrainingConfig"
        assert migration_info.conversion_rules == {}
        assert migration_info.migrated_fields == []
        assert migration_info.skipped_fields == []
        assert migration_info.warnings == []
        assert migration_info.migration_id is not None
        assert isinstance(migration_info.migrated_at, datetime)
        assert migration_info.migrated_by == "parameter_converter"
    
    def test_migration_info_field_tracking(self):
        """测试迁移信息字段跟踪"""
        migration_info = ParameterMigrationInfo(
            source_format="legacy_dict",
            target_format="TrainingConfig",
            conversion_rules={"lr": "learning_rate", "epochs": "epochs"},
            migrated_fields=["lr -> learning_rate", "epochs -> epochs"],
            skipped_fields=["unknown_param"],
            warnings=["参数类型不匹�?]
        )
        
        # 验证字段跟踪
        assert len(migration_info.conversion_rules) == 2
        assert len(migration_info.migrated_fields) == 2
        assert len(migration_info.skipped_fields) == 1
        assert len(migration_info.warnings) == 1
        assert "lr" in migration_info.conversion_rules
        assert "learning_rate" in migration_info.conversion_rules.values()


class TestContractCompatibility:
    """契约兼容性测�?""
    
    def test_training_config_extra_fields_allowed(self):
        """测试TrainingConfig允许额外字段"""
        config_data = {
            "algorithm": "ppo",
            "epochs": 200,
            "custom_field": "custom_value",  # 额外字段
            "another_custom": 42
        }
        
        config = TrainingConfig(**config_data)
        
        # 验证额外字段被保�?        assert hasattr(config, 'custom_field')
        assert config.custom_field == "custom_value"
        assert hasattr(config, 'another_custom')
        assert config.another_custom == 42
    
    def test_training_result_arbitrary_types(self):
        """测试TrainingResult支持任意类型的model字段"""
        # 模拟不同类型的模型对�?        class MockModel:
            def __init__(self, name):
                self.name = name
        
        mock_model = MockModel("test_model")
        
        result = TrainingResult(
            success=True,
            model=mock_model,
            metrics={"accuracy": 0.95}
        )
        
        # 验证任意类型模型被接�?        assert result.model is not None
        assert result.model.name == "test_model"
        assert result.success is True
    
    def test_evaluation_metrics_extra_fields(self):
        """测试EvaluationMetrics允许额外指标"""
        metrics_data = {
            "accuracy": 0.95,
            "loss": 0.05,
            "custom_metric": 0.88,  # 自定义指�?            "domain_specific_score": 42.5
        }
        
        metrics = EvaluationMetrics(**metrics_data)
        
        # 验证额外指标被保�?        assert metrics.accuracy == 0.95
        assert hasattr(metrics, 'custom_metric')
        assert metrics.custom_metric == 0.88
        assert hasattr(metrics, 'domain_specific_score')
        assert metrics.domain_specific_score == 42.5


class TestContractIntegration:
    """契约集成测试"""
    
    def test_complete_training_workflow_contracts(self):
        """测试完整训练工作流的契约使用"""
        # 1. 创建训练配置
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=50,
            batch_size=64,
            learning_rate=0.0003,
            evaluation_episodes=50
        )
        
        # 2. 创建评估指标
        evaluation = EvaluationMetrics(
            accuracy=0.92,
            mean_reward=150.5,
            std_reward=25.3,
            training_time=3600.0,
            sample_count=1000
        )
        
        # 3. 创建训练结果
        result = TrainingResult(
            success=True,
            metrics={"final_reward": 150.5, "convergence_loss": 0.01},
            evaluation=evaluation,
            training_time=3600.0,
            metadata={"algorithm_version": "1.2.0", "environment": "test"}
        )
        
        # 4. 验证完整工作�?        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 50
        assert result.success is True
        assert result.evaluation.accuracy == 0.92
        assert result.training_time == 3600.0
        
        # 5. 验证审计字段
        assert config.trace_id is not None
        assert result.trace_id is not None
        assert evaluation.evaluated_at is not None
    
    def test_contract_serialization_compatibility(self):
        """测试契约序列化兼容�?""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SAC,
            epochs=100,
            rl_params={"buffer_size": 500000, "tau": 0.01}
        )
        
        # 测试序列�?        config_dict = config.model_dump()
        assert isinstance(config_dict, dict)
        assert config_dict['algorithm'] == TrainingAlgorithm.SAC  # 枚举对象保持不变
        assert config_dict['epochs'] == 100
        
        # 测试反序列化
        restored_config = TrainingConfig(**config_dict)
        assert restored_config.algorithm == TrainingAlgorithm.SAC
        assert restored_config.epochs == 100
        assert restored_config.rl_params == config.rl_params


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

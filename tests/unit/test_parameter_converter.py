"""
参数转换工具单元测试

验证参数转换工具的核心功能，包括遗留参数转换、算法识别�?参数提取和验证等功能的正确性�?
测试覆盖�?1. 遗留配置转换测试
2. 算法识别测试
3. 参数提取测试
4. 验证功能测试
5. 边界情况测试
"""

from unittest.mock import patch

import pytest

from contracts.training_contracts import (
    ParameterMigrationInfo,
    TrainingAlgorithm,
    TrainingConfig,
    TrainingMode,
)
from zcore.training.parameter_converter import (
    ParameterConverter,
    convert_legacy_training_config,
    extract_algorithm_specific_params,
)


class TestParameterConverter:
    """参数转换器核心功能测�?""
    
    def test_convert_legacy_config_basic(self):
        """测试基础遗留配置转换"""
        legacy_config = {
            'algorithm': 'ppo',
            'n_epochs': 200,
            'lr': 0.0003,
            'batch': 64,
            'eval_episodes': 50
        }
        
        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)
        
        # 验证转换结果
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 200
        assert config.learning_rate == 0.0003
        assert config.batch_size == 64
        assert config.evaluation_episodes == 50
        
        # 验证迁移信息
        assert migration_info.source_format == "legacy_dict"
        assert migration_info.target_format == "TrainingConfig"
        assert len(migration_info.migrated_fields) > 0
        assert "n_epochs -> epochs" in migration_info.migrated_fields
        assert "lr -> learning_rate" in migration_info.migrated_fields
    
    def test_convert_legacy_config_with_hint(self):
        """测试带算法提示的遗留配置转换"""
        legacy_config = {
            'n_epochs': 100,
            'learning_rate': 0.001,
            'buffer_size': 1000000,
            'tau': 0.005
        }
        
        config, migration_info = ParameterConverter.convert_legacy_config(
            legacy_config, algorithm_hint='sac'
        )
        
        # 验证算法提示生效
        assert config.algorithm == TrainingAlgorithm.SAC
        assert config.rl_params is not None
        assert 'buffer_size' in config.rl_params
        assert 'tau' in config.rl_params
        assert config.rl_params['buffer_size'] == 1000000
        assert config.rl_params['tau'] == 0.005
    
    def test_algorithm_identification_from_config(self):
        """测试从配置中识别算法"""
        # 测试PPO识别
        ppo_config = {'n_steps': 2048, 'clip_range': 0.2, 'gae_lambda': 0.95}
        algorithm = ParameterConverter._identify_algorithm(ppo_config)
        assert algorithm == TrainingAlgorithm.PPO
        
        # 测试SAC识别
        sac_config = {'buffer_size': 1000000, 'tau': 0.005}
        algorithm = ParameterConverter._identify_algorithm(sac_config)
        assert algorithm == TrainingAlgorithm.SAC
        
        # 测试DQN识别
        dqn_config = {'epsilon': 0.1, 'target_network_frequency': 1000}
        algorithm = ParameterConverter._identify_algorithm(dqn_config)
        assert algorithm == TrainingAlgorithm.DQN
        
        # 测试监督学习识别
        sl_config = {'loss_function': 'mse', 'optimizer': 'adam'}
        algorithm = ParameterConverter._identify_algorithm(sl_config)
        assert algorithm == TrainingAlgorithm.SUPERVISED
    
    def test_training_mode_identification(self):
        """测试训练模式识别"""
        # 测试强化学习模式
        rl_config = {'training_mode': 'reinforcement_learning'}
        mode = ParameterConverter._identify_training_mode(rl_config, TrainingAlgorithm.PPO)
        assert mode == TrainingMode.REINFORCEMENT_LEARNING
        
        # 测试监督学习模式
        sl_config = {'training_mode': 'supervised_learning'}
        mode = ParameterConverter._identify_training_mode(sl_config, TrainingAlgorithm.SUPERVISED)
        assert mode == TrainingMode.SUPERVISED_LEARNING
        
        # 测试基于算法推断
        mode = ParameterConverter._identify_training_mode({}, TrainingAlgorithm.SUPERVISED)
        assert mode == TrainingMode.SUPERVISED_LEARNING
        
        mode = ParameterConverter._identify_training_mode({}, TrainingAlgorithm.PPO)
        assert mode == TrainingMode.REINFORCEMENT_LEARNING
    
    def test_extract_rl_params_ppo(self):
        """测试PPO强化学习参数提取"""
        config = {
            'n_steps': 1024,
            'gamma': 0.95,
            'gae_lambda': 0.9,
            'clip_range': 0.1,
            'ent_coef': 0.01,
            'vf_coef': 0.25,
            'max_grad_norm': 1.0
        }
        migration_info = ParameterMigrationInfo(
            source_format="test", target_format="test"
        )
        
        rl_params = ParameterConverter._extract_rl_params(
            config, TrainingAlgorithm.PPO, migration_info
        )
        
        # 验证PPO参数提取
        assert rl_params is not None
        assert rl_params['n_steps'] == 1024
        assert rl_params['gamma'] == 0.95
        assert rl_params['clip_range'] == 0.1
        assert len(migration_info.migrated_fields) == 7
    
    def test_extract_sl_params(self):
        """测试监督学习参数提取"""
        config = {
            'optimizer': 'sgd',
            'loss_function': 'cross_entropy',
            'early_stopping': False,
            'patience': 20,
            'lr_scheduler': 'cosine'
        }
        migration_info = ParameterMigrationInfo(
            source_format="test", target_format="test"
        )
        
        sl_params = ParameterConverter._extract_sl_params(config, migration_info)
        
        # 验证监督学习参数提取
        assert sl_params is not None
        assert sl_params['optimizer'] == 'sgd'
        assert sl_params['loss_function'] == 'cross_entropy'
        assert sl_params['early_stopping'] is False
        assert sl_params['patience'] == 20
        assert len(migration_info.migrated_fields) == 5
    
    def test_extract_algorithm_params(self):
        """测试算法参数提取"""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            batch_size=32,
            learning_rate=0.001,
            rl_params={'n_steps': 2048, 'gamma': 0.99},
            model_params={'hidden_size': 256, 'num_layers': 3},
            env_params={'max_episode_steps': 1000}
        )
        
        params = ParameterConverter.extract_algorithm_params(config)
        
        # 验证基础参数
        assert params['epochs'] == 100
        assert params['batch_size'] == 32
        assert params['learning_rate'] == 0.001
        
        # 验证RL参数
        assert params['n_steps'] == 2048
        assert params['gamma'] == 0.99
        
        # 验证模型参数
        assert params['hidden_size'] == 256
        assert params['num_layers'] == 3
        
        # 验证环境参数
        assert 'env_params' in params
        assert params['env_params']['max_episode_steps'] == 1000


class TestParameterConverterEdgeCases:
    """参数转换器边界情况测�?""
    
    def test_empty_legacy_config(self):
        """测试空遗留配�?""
        config, migration_info = ParameterConverter.convert_legacy_config({})
        
        # 验证默认配置
        assert config.algorithm == TrainingAlgorithm.PPO  # 默认算法
        assert config.epochs == 100  # 默认�?        assert len(migration_info.migrated_fields) == 0
    
    def test_invalid_algorithm_fallback(self):
        """测试无效算法的回退处理"""
        legacy_config = {'algorithm': 'unknown_algo', 'epochs': 50}
        
        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)
        
        # 验证回退到默认算�?        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 50
    
    def test_mixed_parameter_formats(self):
        """测试混合参数格式"""
        legacy_config = {
            'algorithm': 'PPO',  # 大写
            'n_epochs': 150,     # 旧格�?            'learning_rate': 0.0005,  # 新格�?            'batch': 128,        # 简�?            'random_seed': 42,   # 旧字段名
            'model_save_path': '/tmp/model'  # 旧字段名
        }
        
        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)
        
        # 验证混合格式转换
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 150
        assert config.learning_rate == 0.0005
        assert config.batch_size == 128
        assert config.seed == 42
        assert config.save_path == '/tmp/model'
    
    def test_partial_rl_params(self):
        """测试部分RL参数"""
        legacy_config = {
            'algorithm': 'ppo',
            'n_steps': 1024,  # 只有部分PPO参数
            'gamma': 0.95
        }
        
        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)
        
        # 验证部分参数被提�?        assert config.rl_params is not None
        assert config.rl_params['n_steps'] == 1024
        assert config.rl_params['gamma'] == 0.95
    
    @patch('zcore.training.parameter_converter.logger')
    def test_conversion_error_handling(self, mock_logger):
        """测试转换错误处理"""
        # 模拟转换过程中的异常
        with patch.object(ParameterConverter, '_identify_algorithm', side_effect=Exception("Test error")):
            config, migration_info = ParameterConverter.convert_legacy_config({'test': 'value'})
            
            # 验证错误处理
            assert config.algorithm == TrainingAlgorithm.PPO  # 回退配置
            assert len(migration_info.warnings) > 0
            assert "参数转换失败" in migration_info.warnings[0]
            mock_logger.error.assert_called()


class TestParameterValidation:
    """参数验证测试"""
    
    def test_validate_converted_config_valid(self):
        """测试有效配置验证"""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            batch_size=32,
            learning_rate=0.001,
            rl_params={'n_steps': 2048}
        )
        
        warnings = ParameterConverter.validate_converted_config(config)
        assert len(warnings) == 0
    
    def test_validate_converted_config_invalid_basic_params(self):
        """测试基础参数验证错误"""
        # 注意：由于pydantic验证，这些无效值实际上无法创建TrainingConfig
        # 所以我们测试边界情�?        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=1,  # 最小有效�?            batch_size=1,  # 最小有效�?            learning_rate=0.000001  # 很小但有效的�?        )
        
        warnings = ParameterConverter.validate_converted_config(config)
        # 这些值虽然极端但仍然有效
        assert len(warnings) == 1  # 只有缺少RL参数的警�?        assert "缺少强化学习参数" in warnings[0]
    
    def test_validate_converted_config_missing_algorithm_params(self):
        """测试缺少算法参数的验�?""
        # 强化学习算法缺少RL参数
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SAC,
            rl_params=None
        )
        
        warnings = ParameterConverter.validate_converted_config(config)
        assert len(warnings) == 1
        assert "算法sac缺少强化学习参数" in warnings[0]
        
        # 监督学习算法缺少SL参数
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SUPERVISED,
            sl_params=None
        )
        
        warnings = ParameterConverter.validate_converted_config(config)
        assert len(warnings) == 1
        assert "监督学习算法缺少监督学习参数" in warnings[0]


class TestConvenienceFunctions:
    """便捷函数测试"""
    
    def test_convert_legacy_training_config(self):
        """测试便捷转换函数"""
        legacy_config = {
            'algorithm': 'sac',
            'epochs': 200,
            'lr': 0.0003
        }
        
        config = convert_legacy_training_config(legacy_config)
        
        # 验证转换结果
        assert isinstance(config, TrainingConfig)
        assert config.algorithm == TrainingAlgorithm.SAC
        assert config.epochs == 200
        assert config.learning_rate == 0.0003
    
    @patch('zcore.training.parameter_converter.logger')
    def test_convert_legacy_training_config_with_warnings(self, mock_logger):
        """测试带警告的便捷转换函数"""
        # 创建会产生验证警告的配置
        legacy_config = {
            'algorithm': 'ppo',
            'epochs': 50
            # 缺少RL参数，会产生警告
        }
        
        config = convert_legacy_training_config(legacy_config)
        
        # 验证警告被记�?        assert isinstance(config, TrainingConfig)
        mock_logger.warning.assert_called()
    
    def test_extract_algorithm_specific_params_function(self):
        """测试算法参数提取便捷函数"""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.DQN,
            epochs=100,
            rl_params={'buffer_size': 50000, 'epsilon': 0.1}
        )
        
        params = extract_algorithm_specific_params(config)
        
        # 验证参数提取
        assert params['epochs'] == 100
        assert params['buffer_size'] == 50000
        assert params['epsilon'] == 0.1
    
    def test_extract_algorithm_specific_params_with_target(self):
        """测试指定目标算法的参数提�?""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            rl_params={'n_steps': 2048},
            legacy_params={'custom_param': 'value'}
        )
        
        params = extract_algorithm_specific_params(config, 'ppo')
        
        # 验证参数提取
        assert params['epochs'] == 100
        assert params['n_steps'] == 2048
        assert params['custom_param'] == 'value'  # 遗留参数被包�?

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

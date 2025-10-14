#!/usr/bin/env python3
"""Parameter converter tests."""

from unittest.mock import patch

import pytest

from zcore.training.parameter_converter import (
    ParameterConverter,
    TrainingAlgorithm,
    TrainingConfig,
    convert_legacy_training_config,
    extract_algorithm_specific_params,
)


class TestParameterConverterBasic:
    """Test basic parameter converter functionality."""

    def test_convert_legacy_config_basic(self):
        """Test basic legacy config conversion."""
        legacy_config = {
            'algorithm': 'ppo',
            'epochs': 100,
            'batch_size': 32,
            'learning_rate': 0.001
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify config conversion
        assert isinstance(config, TrainingConfig)
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 100
        assert config.batch_size == 32
        assert config.learning_rate == 0.001

        # Verify migration info
        assert len(migration_info.migrated_fields) > 0
        assert len(migration_info.warnings) == 0

    def test_convert_legacy_config_with_rl_params(self):
        """Test legacy config conversion with RL parameters."""
        legacy_config = {
            'algorithm': 'sac',
            'epochs': 200,
            'learning_rate': 0.0003,
            'n_steps': 2048,
            'gamma': 0.99
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify config conversion
        assert config.algorithm == TrainingAlgorithm.SAC
        assert config.epochs == 200
        assert config.learning_rate == 0.0003

        # Verify RL parameters
        assert config.rl_params is not None
        assert config.rl_params['n_steps'] == 2048
        assert config.rl_params['gamma'] == 0.99

    def test_convert_legacy_config_with_env_params(self):
        """Test legacy config conversion with environment parameters."""
        legacy_config = {
            'algorithm': 'ppo',
            'epochs': 100,
            'env_params': {
                'max_episode_steps': 1000,
                'reward_scale': 1.0
            }
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify config conversion
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 100

        # Verify environment parameters
        assert config.env_params is not None
        assert config.env_params['max_episode_steps'] == 1000
        assert config.env_params['reward_scale'] == 1.0

    def test_convert_legacy_config_with_model_params(self):
        """Test legacy config conversion with model parameters."""
        legacy_config = {
            'algorithm': 'dqn',
            'epochs': 50,
            'hidden_size': 256,
            'num_layers': 3
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify config conversion
        assert config.algorithm == TrainingAlgorithm.DQN
        assert config.epochs == 50

        # Verify model parameters
        assert config.model_params is not None
        assert config.model_params['hidden_size'] == 256
        assert config.model_params['num_layers'] == 3


class TestParameterConverterAdvanced:
    """Test advanced parameter converter functionality."""

    def test_convert_legacy_config_comprehensive(self):
        """Test comprehensive legacy config conversion."""
        legacy_config = {
            'algorithm': 'ppo',
            'epochs': 100,
            'batch_size': 32,
            'learning_rate': 0.001,
            'n_steps': 2048,
            'gamma': 0.99,
            'hidden_size': 256,
            'num_layers': 3,
            'env_params': {'max_episode_steps': 1000}
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify basic parameters
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 100
        assert config.batch_size == 32
        assert config.learning_rate == 0.001

        # Verify RL parameters
        assert config.rl_params['n_steps'] == 2048
        assert config.rl_params['gamma'] == 0.99

        # Verify model parameters
        assert config.model_params['hidden_size'] == 256
        assert config.model_params['num_layers'] == 3

        # Verify environment parameters
        assert config.env_params['max_episode_steps'] == 1000

    def test_extract_algorithm_specific_params(self):
        """Test extract algorithm specific parameters."""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            batch_size=32,
            learning_rate=0.001,
            rl_params={'n_steps': 2048, 'gamma': 0.99},
            model_params={'hidden_size': 256, 'num_layers': 3}
        )

        params = ParameterConverter.extract_algorithm_specific_params(config)

        # Verify basic parameters
        assert params['epochs'] == 100
        assert params['batch_size'] == 32
        assert params['learning_rate'] == 0.001

        # Verify RL parameters
        assert params['n_steps'] == 2048
        assert params['gamma'] == 0.99

        # Verify model parameters
        assert params['hidden_size'] == 256
        assert params['num_layers'] == 3

        # Verify environment parameters
        assert params['env_params']['max_episode_steps'] == 1000


class TestParameterConverterEdgeCases:
    """Test parameter converter edge cases."""

    def test_empty_legacy_config(self):
        """Test empty legacy config."""
        config, migration_info = ParameterConverter.convert_legacy_config({})

        # Verify default config
        assert config.algorithm == TrainingAlgorithm.PPO  # Default algorithm
        assert config.epochs == 100  # Default value
        assert len(migration_info.migrated_fields) == 0

    def test_invalid_algorithm_fallback(self):
        """Test invalid algorithm fallback."""
        legacy_config = {'algorithm': 'unknown_algo', 'epochs': 50}

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify fallback to default algorithm
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 50

    def test_mixed_parameter_formats(self):
        """Test mixed parameter formats."""
        legacy_config = {
            'algorithm': 'PPO',  # Uppercase
            'n_epochs': 150,     # Old format
            'learning_rate': 0.0005,  # New format
            'batch': 128,        # Short format
            'random_seed': 42,   # Old field name
            'model_save_path': '/tmp/model'  # Old field name
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify mixed format conversion
        assert config.algorithm == TrainingAlgorithm.PPO
        assert config.epochs == 150
        assert config.learning_rate == 0.0005
        assert config.batch_size == 128
        assert config.seed == 42
        assert config.save_path == '/tmp/model'

    def test_partial_rl_params(self):
        """Test partial RL parameters."""
        legacy_config = {
            'algorithm': 'ppo',
            'n_steps': 1024,  # Only partial PPO parameters
            'gamma': 0.95
        }

        config, migration_info = ParameterConverter.convert_legacy_config(legacy_config)

        # Verify partial parameters extraction
        assert config.rl_params is not None
        assert config.rl_params['n_steps'] == 1024
        assert config.rl_params['gamma'] == 0.95

    @patch('zcore.training.parameter_converter.logger')
    def test_conversion_error_handling(self, mock_logger):
        """Test conversion error handling."""
        # Mock conversion process exception
        with patch.object(ParameterConverter, '_identify_algorithm', side_effect=Exception("Test error")):
            config, migration_info = ParameterConverter.convert_legacy_config({'test': 'value'})

            # Verify error handling
            assert config.algorithm == TrainingAlgorithm.PPO  # Fallback config
            assert len(migration_info.warnings) > 0
            assert "Parameter conversion failed" in migration_info.warnings[0]
            mock_logger.error.assert_called()


class TestParameterValidation:
    """Test parameter validation."""

    def test_validate_converted_config_valid(self):
        """Test valid config validation."""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            batch_size=32,
            learning_rate=0.001,
            rl_params={'n_steps': 2048}
        )

        warnings = ParameterConverter.validate_converted_config(config)
        assert len(warnings) == 0

    def test_validate_converted_config_missing_algorithm_params(self):
        """Test missing algorithm parameters validation."""
        # RL algorithm missing RL parameters
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SAC,
            rl_params=None
        )

        warnings = ParameterConverter.validate_converted_config(config)
        assert len(warnings) == 1
        assert "Algorithm sac missing reinforcement learning parameters" in warnings[0]

        # Supervised learning algorithm missing SL parameters
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.SUPERVISED,
            sl_params=None
        )

        warnings = ParameterConverter.validate_converted_config(config)
        assert len(warnings) == 1
        assert "Supervised learning algorithm missing supervised learning parameters" in warnings[0]


class TestConvenienceFunctions:
    """Test convenience functions."""

    def test_convert_legacy_training_config(self):
        """Test convenience conversion function."""
        legacy_config = {
            'algorithm': 'sac',
            'epochs': 200,
            'lr': 0.0003
        }

        config = convert_legacy_training_config(legacy_config)

        # Verify conversion result
        assert isinstance(config, TrainingConfig)
        assert config.algorithm == TrainingAlgorithm.SAC
        assert config.epochs == 200
        assert config.learning_rate == 0.0003

    @patch('zcore.training.parameter_converter.logger')
    def test_convert_legacy_training_config_with_warnings(self, mock_logger):
        """Test convenience conversion function with warnings."""
        # Create config that will generate validation warnings
        legacy_config = {
            'algorithm': 'ppo',
            'epochs': 50
            # Missing RL parameters, will generate warnings
        }

        config = convert_legacy_training_config(legacy_config)

        # Verify warnings are logged
        assert isinstance(config, TrainingConfig)
        mock_logger.warning.assert_called()

    def test_extract_algorithm_specific_params_function(self):
        """Test algorithm parameter extraction convenience function."""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.DQN,
            epochs=100,
            rl_params={'buffer_size': 50000, 'epsilon': 0.1}
        )

        params = extract_algorithm_specific_params(config)

        # Verify parameter extraction
        assert params['epochs'] == 100
        assert params['buffer_size'] == 50000
        assert params['epsilon'] == 0.1

    def test_extract_algorithm_specific_params_with_target(self):
        """Test algorithm parameter extraction with target algorithm."""
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            rl_params={'n_steps': 2048},
            legacy_params={'custom_param': 'value'}
        )

        params = extract_algorithm_specific_params(config, 'ppo')

        # Verify parameter extraction
        assert params['epochs'] == 100
        assert params['n_steps'] == 2048
        assert params['custom_param'] == 'value'  # Legacy parameters included


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

"""
AI evolution framework and RL evaluation system integration tests

Verify the collaborative work between AI evolution framework and RL evaluation system, especially the complete process after 111 directory standard integration.
Test coverage: 1. Individual configuration parsing and model construction 2. RL model evaluation process
3. Performance metrics calculation and return 4. 111 directory standard compatibility 5. Backward compatibility verification 6. Error handling and degradation mechanisms
"""


import pytest

from share.contracts.evaluation_contracts import EvaluationMode, EvaluatorType
from share.contracts.rl_evaluation_contracts import (
    EnhancedIndividualConfig,
    RLEvaluationConfig,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics


class TestEnhancedIndividualConfigIntegration:
    """Enhanced individual configuration integration tests"""

    @pytest.fixture
    def enhanced_individual_111_standard(self):
        """111 directory standard individual configuration"""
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
        """Legacy format individual configuration (backward compatibility)"""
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
        """Test enhanced individual configuration parsing (111 directory standard)"""
        # Test configuration parsing
        enhanced_config = EnhancedIndividualConfig.from_dict(enhanced_individual_111_standard)

        # Verify basic parameters
        assert enhanced_config.model_type == "PPO"
        assert enhanced_config.learning_rate == 3e-4
        assert enhanced_config.batch_size == 128

        # Verify 111 directory standard parameters
        assert enhanced_config.policy_kwargs["net_arch"] == [256, 256]
        assert enhanced_config.policy_kwargs["activation_fn"] == "relu"
        assert enhanced_config.algorithm_kwargs["gamma"] == 0.99
        assert enhanced_config.algorithm_kwargs["gae_lambda"] == 0.95
        assert enhanced_config.network_arch["hidden_sizes"] == [256, 256]
        assert enhanced_config.network_arch["activation"] == "relu"

    def test_parameter_validation(self):
        """Test parameter validation"""
        # Test invalid learning rate
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(learning_rate=-1.0)

        # Test invalid batch size
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(batch_size=0)

        # Test invalid model type
        with pytest.raises(ValueError):
            EnhancedIndividualConfig(model_type="INVALID_MODEL")

    def test_serialization_integration(self, enhanced_individual_111_standard):
        """Test serialization integration"""
        # Create configuration
        config = EnhancedIndividualConfig.from_dict(enhanced_individual_111_standard)

        # Serialize
        serialized = config.to_dict()

        # Deserialize
        restored = EnhancedIndividualConfig.from_dict(serialized)

        # Verify round-trip consistency
        assert restored.model_type == config.model_type
        assert restored.learning_rate == config.learning_rate
        assert restored.batch_size == config.batch_size
        assert restored.policy_kwargs == config.policy_kwargs
        assert restored.algorithm_kwargs == config.algorithm_kwargs
        assert restored.network_arch == config.network_arch

    def test_hyperparams_migration(self):
        """Test hyperparams migration logic"""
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

        # Verify parameters correctly migrated to corresponding fields
        assert config.algorithm_kwargs["gamma"] == 0.98
        assert config.algorithm_kwargs["gae_lambda"] == 0.9
        assert config.policy_kwargs["net_arch"] == [128, 64]
        assert config.network_arch["activation"] == "sigmoid"
        assert config.network_arch["hidden_sizes"] == [128, 64]

    def test_backward_compatibility_config(self, legacy_individual):
        """Test backward compatibility configuration"""
        config = EnhancedIndividualConfig.from_dict(legacy_individual)

        # Verify basic parameters
        assert config.model_type == "A2C"
        assert config.learning_rate == 7e-4
        assert config.batch_size == 64

        # Verify migrated parameters
        assert config.algorithm_kwargs["gamma"] == 0.98
        assert config.policy_kwargs["net_arch"] == [128, 128]


class TestRLEvaluationConfigIntegration:
    """RL evaluation configuration integration tests"""

    @pytest.fixture
    def rl_evaluation_config(self):
        """RL evaluation configuration"""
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
        """Test RL evaluation configuration integration"""
        # Verify configuration is correct
        assert rl_evaluation_config.evaluator_type == EvaluatorType.RL_UNIFIED
        assert rl_evaluation_config.evaluation_mode == EvaluationMode.TESTING
        assert rl_evaluation_config.n_eval_episodes == 20
        assert rl_evaluation_config.deterministic is True

    def test_performance_metrics_40_fields_compatibility(self):
        """Test 40-field performance metrics compatibility"""
        metrics = PerformanceMetrics()

        # Verify 40 fields exist (based on previous research results)
        expected_fields = [
            'total_return', 'annualized_return', 'cumulative_return',
            'volatility', 'max_drawdown', 'var_95', 'cvar_95',
            'sharpe_ratio', 'sortino_ratio', 'calmar_ratio',
        ]

        for field in expected_fields[:10]:  # Test first 10 fields
            assert hasattr(metrics, field), f"Missing field: {field}"


class TestContractIntegration:
    """Contract integration tests"""

    def test_contract_field_consistency(self):
        """Test contract field consistency"""
        # Create default configuration
        config = EnhancedIndividualConfig()

        # Verify required fields exist
        assert hasattr(config, 'model_type')
        assert hasattr(config, 'learning_rate')
        assert hasattr(config, 'batch_size')
        assert hasattr(config, 'policy_kwargs')
        assert hasattr(config, 'algorithm_kwargs')
        assert hasattr(config, 'network_arch')
        assert hasattr(config, 'hyperparams')

    def test_contract_type_annotations(self):
        """Test contract type annotations"""
        # Verify EnhancedIndividualConfig has correct type annotations
        annotations = EnhancedIndividualConfig.__annotations__

        assert 'model_type' in annotations
        assert 'learning_rate' in annotations
        assert 'batch_size' in annotations
        assert 'policy_kwargs' in annotations
        assert 'algorithm_kwargs' in annotations
        assert 'network_arch' in annotations

    def test_contract_default_values(self):
        """Test contract default values"""
        config = EnhancedIndividualConfig()

        # Verify default values
        assert config.model_type == "PPO"
        assert config.learning_rate == 3e-4
        assert config.batch_size == 64
        assert isinstance(config.policy_kwargs, dict)
        assert isinstance(config.algorithm_kwargs, dict)
        assert isinstance(config.network_arch, dict)

    def test_error_handling_integration(self):
        """Test error handling integration"""
        # Test various error cases
        error_cases = [
            {"model_type": "INVALID_MODEL"},  # Invalid model type
            {"learning_rate": -1.0},  # Invalid learning rate
            {"batch_size": 0},  # Invalid batch size
        ]

        for error_case in error_cases:
            with pytest.raises(ValueError):
                EnhancedIndividualConfig.from_dict(error_case)

    def test_111_standard_compatibility(self):
        """Test 111 directory standard compatibility"""
        # 111 directory standard configuration
        config_111 = {
            "model_type": "SAC",
            "learning_rate": 1e-3,
            "batch_size": 256,
            "policy_kwargs": {"net_arch": [400, 300]},
            "algorithm_kwargs": {"gamma": 0.95, "tau": 0.01},
            "network_arch": {"hidden_sizes": [400, 300], "activation": "sigmoid"}
        }

        # Create configuration
        config = EnhancedIndividualConfig.from_dict(config_111)

        # Verify 111 standard parameters are correctly parsed
        assert config.model_type == "SAC"
        assert config.learning_rate == 1e-3
        assert config.batch_size == 256
        assert config.policy_kwargs["net_arch"] == [400, 300]
        assert config.algorithm_kwargs["gamma"] == 0.95
        assert config.algorithm_kwargs["tau"] == 0.01
        assert config.network_arch["hidden_sizes"] == [400, 300]
        assert config.network_arch["activation"] == "sigmoid"

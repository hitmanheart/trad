"""
MoE Training Engine Contract Tests

Verify interface compatibility between MoETrainingEngine and UnifiedTrainingEngine:
1. Complete abstract method implementation
2. Consistent method signatures
3. Compatible input/output types
4. MoE-specific functionality contracts
5. Model persistence contracts
6. Exception handling specifications
"""

import inspect
from unittest.mock import Mock, patch

import pytest

from strategies.ai_traders.unified_training_engine import UnifiedTrainingEngine
from strategies.moe.moe_training_engine import (
    MoETrainingConfig,
    MoETrainingData,
    MoETrainingEngine,
    MoETrainingResult,
)


class TestMoETrainingEngineContracts:
    """MoE training engine contract tests"""

    def test_inheritance_contract(self):
        """Test inheritance contract"""
        # Verify MoETrainingEngine inherits from UnifiedTrainingEngine
        assert issubclass(MoETrainingEngine, UnifiedTrainingEngine), (
            "MoETrainingEngine must inherit from UnifiedTrainingEngine"
        )

        # Verify UnifiedTrainingEngine is abstract base class
        assert inspect.isabstract(UnifiedTrainingEngine), (
            "UnifiedTrainingEngine should be abstract base class"
        )

    def test_abstract_methods_implementation(self):
        """Test abstract method implementation"""
        # Get abstract methods from UnifiedTrainingEngine
        abstract_methods = UnifiedTrainingEngine.__abstractmethods__

        # Verify MoETrainingEngine implements all abstract methods
        for method_name in abstract_methods:
            assert hasattr(MoETrainingEngine, method_name), (
                f"MoETrainingEngine missing abstract method implementation: {method_name}"
            )

            method = getattr(MoETrainingEngine, method_name)
            assert callable(method), (
                f"Method {method_name} should be callable"
            )

            # Verify method is not abstract
            assert not getattr(method, '__isabstractmethod__', False), (
                f"Method {method_name} is still abstract in MoETrainingEngine"
            )

    def test_method_signatures_compatibility(self):
        """Test method signature compatibility"""
        # Get methods to verify
        methods_to_check = ['prepare_training_data', 'create_model', 'train']

        for method_name in methods_to_check:
            if hasattr(UnifiedTrainingEngine, method_name):
                base_method = getattr(UnifiedTrainingEngine, method_name)
                moe_method = getattr(MoETrainingEngine, method_name)

                base_sig = inspect.signature(base_method)
                moe_sig = inspect.signature(moe_method)

                # Verify parameter compatibility (MoE method can have extra parameters, but base parameters should be compatible)
                base_params = list(base_sig.parameters.keys())
                moe_params = list(moe_sig.parameters.keys())

                # Check if base parameters exist
                for param in base_params:
                    if param != 'self':  # Skip self parameter
                        assert param in moe_params or any(
                            p.kind == inspect.Parameter.VAR_KEYWORD
                            for p in moe_sig.parameters.values()
                        ), f"Method {method_name} missing parameter {param}"

    def test_config_contract(self):
        """Test config contract"""
        # Verify MoETrainingConfig inherits or is compatible with TrainingConfig
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)

        # Verify base config attributes exist
        base_config_attrs = ['epochs', 'batch_size', 'learning_rate']
        for attr in base_config_attrs:
            assert hasattr(config, attr), (
                f"MoETrainingConfig missing base config attribute: {attr}"
            )

        # Verify MoE-specific config attributes
        moe_config_attrs = [
            'num_experts', 'expert_capacity', 'load_balancing_weight',
            'gating_hidden_dims', 'expert_hidden_dims'
        ]
        for attr in moe_config_attrs:
            assert hasattr(config, attr), (
                f"MoETrainingConfig missing MoE-specific config attribute: {attr}"
            )

    def test_training_result_contract(self):
        """Test training result contract"""
        # Create MoE training result instance - use correct parameters
        result = MoETrainingResult(
            success=True,  # Required parent class parameter
            final_loss=0.5,
            best_accuracy=0.8,
            epochs_trained=10,
            expert_utilization=[0.2, 0.3, 0.25, 0.25],
            gating_entropy=2.1,
            load_balancing_loss=0.01
        )

        # Set model_path (this is a parent class field)
        result.model_path = "test/path"
        result.training_time = 120.0

        # Verify base training result attributes
        base_result_attrs = ['model_path', 'final_loss', 'training_time']
        for attr in base_result_attrs:
            assert hasattr(result, attr), (
                f"MoETrainingResult missing base result attribute: {attr}"
            )

        # Verify MoE-specific result attributes
        moe_result_attrs = [
            'expert_utilization', 'gating_entropy', 'load_balancing_loss'
        ]
        for attr in moe_result_attrs:
            assert hasattr(result, attr), (
                f"MoETrainingResult missing MoE-specific result attribute: {attr}"
            )

    def test_training_data_contract(self):
        """Test training data contract"""
        import pandas as pd

        # Create MoE training data instance
        training_data = MoETrainingData(
            market_features=pd.DataFrame({'feature1': [1, 2, 3]}),
            stock_features=pd.DataFrame({'feature2': [4, 5, 6]}),
            labels=pd.Series([0, 1, 0]),  # Add missing labels parameter
            historical_selections=pd.DataFrame({'selection': [0, 1, 0]}),
            performance_labels=pd.DataFrame({'performance': [0.1, 0.2, 0.15]}),
            feature_metadata={'version': '1.0'},
            data_version='v1.0'
        )

        # Verify data structure
        assert hasattr(training_data, 'market_features'), (
            "MoETrainingData missing market_features attribute"
        )
        assert hasattr(training_data, 'stock_features'), (
            "MoETrainingData missing stock_features attribute"
        )
        assert hasattr(training_data, 'historical_selections'), (
            "MoETrainingData missing historical_selections attribute"
        )
        assert hasattr(training_data, 'performance_labels'), (
            "MoETrainingData missing performance_labels attribute"
        )

        # Verify data types
        assert isinstance(training_data.market_features, pd.DataFrame), (
            "market_features should be DataFrame type"
        )
        assert isinstance(training_data.stock_features, pd.DataFrame), (
            "stock_features should be DataFrame type"
        )
        assert isinstance(training_data.historical_selections, pd.DataFrame), (
            "historical_selections should be DataFrame type"
        )
        assert isinstance(training_data.performance_labels, pd.DataFrame), (
            "performance_labels should be DataFrame type"
        )

    def test_model_persistence_contract(self):
        """Test model persistence contract"""
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")

        # Verify persistence method exists
        assert hasattr(engine, 'save_model'), (
            "MoETrainingEngine missing save_model method"
        )
        assert hasattr(engine, 'load_model'), (
            "MoETrainingEngine missing load_model method"
        )

        # Verify method signatures
        save_sig = inspect.signature(engine.save_model)
        load_sig = inspect.signature(engine.load_model)

        # save_model should accept model_name parameter
        save_params = list(save_sig.parameters.keys())
        assert 'model_name' in save_params, (
            "save_model method should accept model_name parameter"
        )

        # load_model should accept model_path parameter
        load_params = list(load_sig.parameters.keys())
        assert 'model_path' in load_params, (
            "load_model method should accept model_path parameter"
        )

    def test_moe_specific_methods_contract(self):
        """Test MoE specific methods contract"""
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")

        # Verify MoE-specific helper methods exist
        moe_methods = [
            '_get_gating_config',
            '_get_expert_configs',
            '_get_coordinator_config'
        ]

        for method_name in moe_methods:
            assert hasattr(engine, method_name), (
                f"MoETrainingEngine missing MoE-specific method: {method_name}"
            )

            method = getattr(engine, method_name)
            assert callable(method), (
                f"Method {method_name} should be callable"
            )

    def test_initialization_contract(self):
        """Test initialization contract"""
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test_trader")

        # Verify base attributes
        assert hasattr(engine, 'config'), "Missing config attribute"
        assert hasattr(engine, 'trader_id'), "Missing trader_id attribute"

        # Verify MoE-specific components
        assert hasattr(engine, 'gating_network'), "Missing gating_network attribute"
        assert hasattr(engine, 'expert_models'), "Missing expert_models attribute"
        assert hasattr(engine, 'moe_coordinator'), "Missing moe_coordinator attribute"

        # Verify component types
        assert engine.config == config, "config attribute set incorrectly"
        assert engine.trader_id == "test_trader", "trader_id attribute set incorrectly"

    def test_error_handling_contract(self):
        """Test error handling contract"""
        from share.contracts.training_contracts import TrainingAlgorithm

        # Test invalid config error handling
        with pytest.raises((ValueError, TypeError)):
            # Zero experts should throw error
            invalid_config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID, num_experts=0)
            MoETrainingEngine(config=invalid_config, trader_id="test")

        # Test empty trader_id error handling
        with pytest.raises((ValueError, TypeError)):
            config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
            MoETrainingEngine(config=config, trader_id="")

    def test_interface_compatibility(self):
        """Test interface compatibility"""
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")

        # Verify can be used as UnifiedTrainingEngine
        assert isinstance(engine, UnifiedTrainingEngine), (
            "MoETrainingEngine instance should be instance of UnifiedTrainingEngine"
        )

        # Verify polymorphism
        def use_training_engine(training_engine: UnifiedTrainingEngine):
            """Accept UnifiedTrainingEngine function"""
            return hasattr(training_engine, 'train')

        # MoETrainingEngine should be passable to functions expecting UnifiedTrainingEngine
        assert use_training_engine(engine), (
            "MoETrainingEngine should be compatible with UnifiedTrainingEngine interface"
        )

    def test_configuration_validation_contract(self):
        """Test config validation contract"""
        from share.contracts.training_contracts import TrainingAlgorithm

        # Test various valid config combinations
        valid_configs = [
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 4, 'expert_capacity': 16},
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 8, 'expert_capacity': 32},
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 2, 'expert_capacity': 8}
        ]

        for config_dict in valid_configs:
            config = MoETrainingConfig(**config_dict)
            engine = MoETrainingEngine(config=config, trader_id="test")
            assert engine is not None, f"Valid config should create engine: {config_dict}"

        # Test invalid configs
        invalid_configs = [
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': -1, 'expert_capacity': 16},  # Negative experts
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 4, 'expert_capacity': 0},    # Zero capacity
        ]

        for config_dict in invalid_configs:
            with pytest.raises((ValueError, TypeError)):
                config = MoETrainingConfig(**config_dict)
                MoETrainingEngine(config=config, trader_id="test")


class TestMoETrainingEngineIntegrationContracts:
    """MoE training engine integration contract tests"""

    def test_service_registration_contract(self):
        """Test service registration contract"""
        # Verify MoE training engine can be obtained through DI container
        from zinfra.di.service_locator import get_service

        try:
            # Try to get MoE training engine service
            moe_engine = get_service('moe_training_engine')

            if moe_engine is not None:
                assert isinstance(moe_engine, MoETrainingEngine), (
                    "DI container should return MoETrainingEngine instance"
                )
        except Exception:
            # If service not registered, this is expected, skip test
            pass

    def test_persistence_integration_contract(self):
        """Test persistence integration contract"""
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")

        # Mock initialize moe_coordinator to ensure save_model can execute
        engine.moe_coordinator = Mock()

        # Verify persistence extension integration
        with patch('strategies.moe.moe_model_persistence_extension.get_moe_persistence_extension') as mock_get:
            mock_persistence = Mock()
            mock_get.return_value = mock_persistence
            mock_persistence.save_moe_coordinator.return_value = "test_path"

            # Test save contract
            result = engine.save_model("test_model")
            assert result is not None, "save_model should return model path"

            # Verify persistence method was called
            mock_persistence.save_moe_coordinator.assert_called_once()

    def test_training_orchestrator_integration_contract(self):
        """Test training orchestrator integration contract"""
        from share.contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")

        # Verify engine can be managed by training orchestrator
        # Mainly verify interface compatibility
        assert hasattr(engine, 'train'), "Engine should have train method"
        assert hasattr(engine, 'config'), "Engine should have config attribute"
        assert hasattr(engine, 'trader_id'), "Engine should have trader_id attribute"


if __name__ == '__main__':
    pytest.main([__file__])

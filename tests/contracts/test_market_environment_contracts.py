#!/usr/bin/env python3
"""
Market environment functionality contract tests

Verify the contract consistency of market environment identification and data partitioning functions.
"""

import inspect
from unittest.mock import Mock

import pandas as pd
import pytest

from config.unified_config_v2 import UnifiedConfigManagerV2
from share.types.business_types import TraderType
from tests.base import BaseTestCase
from zcore.domain.environment_data_partitioner import EnvironmentDataPartitioner
from zcore.domain.market_env_judge import MarketEnvironment, MarketEnvJudge


class TestMarketEnvironmentEnumContract:
    """MarketEnvironment enum contract tests"""

    def test_enum_values_consistency(self):
        """Test enum values consistency"""
        expected_values = {"bull_market", "bear_market", "sideways", "high_vol", "low_vol"}
        actual_values = {env.value for env in MarketEnvironment}

        assert actual_values == expected_values, (
            f"MarketEnvironment enum values mismatch: expected {expected_values}, actual {actual_values}"
        )

    def test_enum_names_consistency(self):
        """Test enum names consistency"""
        expected_names = {
            "BULL_MARKET",
            "BEAR_MARKET",
            "SIDEWAYS_MARKET",
            "HIGH_VOLATILITY",
            "LOW_VOLATILITY",
        }
        actual_names = {env.name for env in MarketEnvironment}

        assert actual_names == expected_names, (
            f"MarketEnvironment enum names mismatch: expected {expected_names}, actual {actual_names}"
        )

    def test_enum_completeness(self):
        """Test enum completeness"""
        # Verify enum contains all necessary market environment types
        assert len(MarketEnvironment) == 5, "MarketEnvironment should contain 5 environment types"

        # Verify each enum value is a string
        for env in MarketEnvironment:
            assert isinstance(env.value, str), f"Enum value {env.name} should be string type"


class TestMarketEnvJudgeContract(BaseTestCase):
    """MarketEnvJudgeService contract tests"""

    def setup_method(self, method=None) -> None:
        """Setup before tests"""
        super().setup_method(method)
        self.judge = MarketEnvJudge()

    def test_class_exists_and_importable(self):
        """Test class existence and importability"""
        assert MarketEnvJudge is not None
        assert inspect.isclass(MarketEnvJudge)

    def test_initialization_contract(self):
        """Test initialization contract"""
        # Test default initialization
        judge = MarketEnvJudge()
        assert judge is not None
        assert hasattr(judge, "config_manager")
        assert hasattr(judge, "logger")
        assert hasattr(judge, "env_config")

        # Test initialization with config manager
        mock_config_manager = Mock(spec=UnifiedConfigManagerV2)
        mock_config_manager.get_config.return_value = {}

        judge_with_config = MarketEnvJudge(config_manager=mock_config_manager)
        assert judge_with_config.config_manager is mock_config_manager

    def test_identify_market_environment_signature(self):
        """Test identify_market_environment method signature"""
        method = MarketEnvJudge.identify_market_environment
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "data" in params
        assert "window" in params

        # Verify default parameter
        window_param = sig.parameters["window"]
        assert window_param.default == 20

    def test_identify_market_environment_input_output_contract(self):
        """Test identify_market_environment input/output contract"""
        # Create test data
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104],
                "volume": [1000000, 1100000, 1200000, 1300000, 1400000],
                "high": [102, 103, 104, 105, 106],
                "low": [98, 99, 100, 101, 102],
                "open": [99, 100, 101, 102, 103],
            }
        )

        result = self.judge.identify_market_environment(test_data)

        # Verify output type
        assert isinstance(result, MarketEnvironment), (
            f"identify_market_environment should return MarketEnvironment type, actual {type(result)}"
        )

    def test_partition_data_by_environment_signature(self):
        """Test partition_data_by_environment method signature"""
        method = MarketEnvJudge.partition_data_by_environment
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "data" in params

    def test_partition_data_by_environment_input_output_contract(self):
        """Test partition_data_by_environment input/output contract"""
        # Create test data
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104] * 20,
                "volume": [1000000, 1100000, 1200000, 1300000, 1400000] * 20,
                "high": [102, 103, 104, 105, 106] * 20,
                "low": [98, 99, 100, 101, 102] * 20,
                "open": [99, 100, 101, 102, 103] * 20,
            }
        )

        result = self.judge.partition_data_by_environment(test_data)

        # Verify output type
        assert isinstance(result, dict), (
            f"partition_data_by_environment should return dict type, actual {type(result)}"
        )

        # Verify dict key types
        for key in result.keys():
            assert isinstance(key, MarketEnvironment), (
                f"Partition dict keys should be MarketEnvironment type, actual {type(key)}"
            )

        # Verify dict value types
        for value in result.values():
            assert isinstance(value, pd.DataFrame), (
                f"Partition dict values should be pd.DataFrame type, actual {type(value)}"
            )

    def test_get_environment_features_signature(self):
        """Test get_environment_features method signature"""
        method = MarketEnvJudge.get_environment_features
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "data" in params

    def test_get_environment_features_input_output_contract(self):
        """Test get_environment_features input/output contract"""
        # Create test data
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104] * 10,
                "volume": [1000000, 1100000, 1200000, 1300000, 1400000] * 10,
                "high": [102, 103, 104, 105, 106] * 10,
                "low": [98, 99, 100, 101, 102] * 10,
                "open": [99, 100, 101, 102, 103] * 10,
            }
        )

        result = self.judge.get_environment_features(test_data)

        # Verify output type
        assert isinstance(result, dict), (
            f"get_environment_features should return dict type, actual {type(result)}"
        )

        # Verify dict value types
        for key, value in result.items():
            assert isinstance(key, str), f"Feature name should be string type, actual {type(key)}"
            assert isinstance(value, (int, float)), (
                f"Feature value should be numeric type, actual {type(value)}"
            )

    def test_validate_environment_partition_signature(self):
        """Test validate_environment_partition method signature"""
        method = MarketEnvJudge.validate_environment_partition
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "partitions" in params

    def test_get_trader_environment_score_signature(self):
        """Test get_trader_environment_score method signature"""
        method = MarketEnvJudge.get_trader_environment_score
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "trader_type" in params
        assert "environment" in params

    def test_get_trader_environment_score_input_output_contract(self):
        """Test get_trader_environment_score input/output contract"""
        for trader_type in TraderType:
            for environment in MarketEnvironment:
                result = self.judge.get_trader_environment_score(trader_type, environment)

                # Verify output type and range
                assert isinstance(result, float), (
                    f"get_trader_environment_score should return float type, actual {type(result)}"
                )
                assert 0.0 <= result <= 1.0, f"Score should be in range 0.0-1.0, actual {result}"

    def test_configuration_integration_contract(self):
        """Test configuration integration contract"""
        # Verify config manager integration
        assert hasattr(self.judge, "config_manager")
        assert hasattr(self.judge, "env_config")

        # Verify config retrieval
        config = self.judge.env_config
        assert isinstance(config, dict)


class TestEnvironmentDataPartitionerContract(BaseTestCase):
    """EnvironmentDataPartitioner contract tests"""

    def setup_method(self, method=None) -> None:
        """Setup before tests"""
        super().setup_method(method)
        self.partitioner = EnvironmentDataPartitioner()

    def test_class_exists_and_importable(self):
        """Test class existence and importability"""
        assert EnvironmentDataPartitioner is not None
        assert inspect.isclass(EnvironmentDataPartitioner)

    def test_initialization_contract(self):
        """Test initialization contract"""
        # Test default initialization
        partitioner = EnvironmentDataPartitioner()
        assert partitioner is not None

        # Verify required attributes
        required_attrs = ["logger", "config"]
        for attr in required_attrs:
            assert hasattr(partitioner, attr), f"Missing required attribute: {attr}"

    def test_partition_by_environment_signature(self):
        """Test partition_by_environment method signature"""
        # Check if method exists as instance method
        assert hasattr(self.partitioner, "partition_by_environment")
        method = self.partitioner.partition_by_environment
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "data" in params
        assert "env_labels" in params

    def test_partition_by_environment_input_output_contract(self):
        """Test partition_by_environment input/output contract"""
        # Create test data
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104] * 10,
                "volume": [1000000, 1100000, 1200000, 1300000, 1400000] * 10,
                "date": pd.date_range("2023-01-01", periods=50),
            }
        )

        # Create environment labels
        env_labels = [MarketEnvironment.BULL_MARKET] * 25 + [MarketEnvironment.BEAR_MARKET] * 25

        result = self.partitioner.partition_by_environment(test_data, env_labels)

        # Verify output type
        assert isinstance(result, dict), (
            f"partition_by_environment should return dict type, actual {type(result)}"
        )

        # Verify dict key types
        for key in result.keys():
            assert isinstance(key, MarketEnvironment), (
                f"Partition dict keys should be MarketEnvironment type, actual {type(key)}"
            )

        # Verify dict value types
        for value in result.values():
            assert isinstance(value, pd.DataFrame), (
                f"Partition dict values should be pd.DataFrame type, actual {type(value)}"
            )

    def test_validate_partition_consistency_signature(self):
        """Test validate_partition_consistency method signature"""
        # Check if method exists as instance method
        assert hasattr(self.partitioner, "validate_partition_consistency")
        method = self.partitioner.validate_partition_consistency
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "partitions" in params

    def test_merge_partitions_signature(self):
        """Test merge_partitions method signature"""
        # Check if method exists as instance method
        assert hasattr(self.partitioner, "merge_partitions")
        method = self.partitioner.merge_partitions
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "partitions" in params

    def test_merge_partitions_input_output_contract(self):
        """Test merge_partitions input/output contract"""
        # Create test partition data
        partitions = {
            MarketEnvironment.BULL_MARKET: pd.DataFrame(
                {"close": [100, 101, 102], "volume": [1000000, 1100000, 1200000]}
            ),
            MarketEnvironment.BEAR_MARKET: pd.DataFrame(
                {"close": [99, 98, 97], "volume": [1200000, 1300000, 1400000]}
            ),
        }

        result = self.partitioner.merge_partitions(partitions)

        # Verify output type
        assert isinstance(result, pd.DataFrame), (
            f"merge_partitions should return pd.DataFrame type, actual {type(result)}"
        )

        # Verify environment label column exists
        assert "environment" in result.columns, "Merged data should contain environment column"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

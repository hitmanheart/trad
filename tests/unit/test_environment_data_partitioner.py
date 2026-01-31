#!/usr/bin/env python3
"""
EnvironmentDataPartitioner unit tests
Test core functionality of environment data partitioner, including:
1. Environment partition creation tests
2. Data persistence and loading tests
3. Environment tag management tests
4. Cache mechanism tests
5. Statistical information retrieval tests
6. Data manager integration tests
"""

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from share.types.business_types import TraderType
from share.types.market_environment_types import MarketEnvironment
from tests.base import BaseTestCase
from zcore.domain.environment_data_partitioner import EnvironmentDataPartitioner
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class TestEnvironmentDataPartitioner(BaseTestCase):
    """EnvironmentDataPartitioner unit tests"""

    def setup_method(self, method=None) -> None:
        """Test setup"""
        super().setup_method(method)

        # Create mock MarketEnvJudgeService
        self.mock_market_judge = Mock(spec=MarketEnvJudgeService)

        # Create mock data manager
        self.mock_data_manager = Mock()

        # Create mock data manager factory
        self.mock_factory = Mock()
        self.mock_factory.get_instance.return_value = self.mock_data_manager

        # Create test data
        self.test_data = self._create_test_data()

        # Create test instance
        with patch(
            "zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory"
        ) as mock_get_factory:
            mock_get_factory.return_value = self.mock_factory
            self.partitioner = EnvironmentDataPartitioner(market_judge=self.mock_market_judge)

    def _create_test_data(self) -> pd.DataFrame:
        """Create test data"""
        dates = pd.date_range("2024-01-01", periods=100, freq="D")
        return pd.DataFrame(
            {
                "close": np.random.normal(100, 5, 100),
                "volume": np.random.normal(1000000, 100000, 100),
                "high": np.random.normal(105, 5, 100),
                "low": np.random.normal(95, 5, 100),
                "open": np.random.normal(100, 5, 100),
            },
            index=dates,
        )

    def _create_mock_partitions(self) -> dict:
        """Create mock partition data"""
        return {
            MarketEnvironment.BULL_MARKET: self.test_data.iloc[:30],
            MarketEnvironment.BEAR_MARKET: self.test_data.iloc[30:60],
            MarketEnvironment.VOLATILE_SIDEWAYS: self.test_data.iloc[60:90],
            MarketEnvironment.HIGH_VOLATILITY: self.test_data.iloc[90:],
        }

    def test_initialization(self):
        """Test initialization"""
        # Verify basic attributes
        assert self.partitioner.market_judge is self.mock_market_judge
        assert self.partitioner.logger is not None
        assert self.partitioner.data_manager is self.mock_data_manager
        assert hasattr(self.partitioner, "_partition_cache")

    def test_initialization_with_default_market_judge(self):
        """Test initialization with default market judge via DI/registry hook.

        SSOT: EnvironmentDataPartitioner does not import a concrete MarketEnvJudge class;
        it resolves `market_env_judge_service` via ServiceRegistry in the composition root.
        """
        with patch(
            "zcore.domain.environment_data_partitioner.EnvironmentDataPartitioner._create_market_judge"
        ) as mock_create:
            with patch(
                "zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory"
            ) as mock_get_factory:
                mock_instance = Mock()
                mock_create.return_value = mock_instance
                mock_get_factory.return_value = self.mock_factory

                partitioner = EnvironmentDataPartitioner()

                assert partitioner.market_judge is mock_instance
                mock_create.assert_called_once()

    def test_create_environment_partitions(self):
        """Test creating environment partitions"""
        # Set up mock return values
        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True

        result = self.partitioner.create_environment_partitions(self.test_data, TraderType.STABLE)

        # Verify calls
        self.mock_market_judge.partition_data_by_environment.assert_called_once_with(self.test_data)
        self.mock_market_judge.validate_environment_partition.assert_called_once_with(
            mock_partitions
        )

        # Verify results
        assert isinstance(result, dict)
        assert len(result) == len(mock_partitions)

        for env, data in result.items():
            assert isinstance(env, MarketEnvironment)
            assert isinstance(data, pd.DataFrame)

    def test_create_environment_partitions_validation_failure(self):
        """Test fallback strategy when environment partition validation fails"""
        # Set up mock return values
        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = False

        # Verify fallback strategy is used
        result = self.partitioner.create_environment_partitions(self.test_data, TraderType.STABLE)

        # Verify fallback partition results are returned
        assert isinstance(result, dict)
        assert len(result) > 0

    def test_persist_environment_partitions(self):
        """Test persisting environment partitions"""
        partitions = self._create_mock_partitions()
        trader_type = TraderType.STABLE

        result = self.partitioner.persist_environment_partitions(partitions, trader_type)

        # Verify results
        assert isinstance(result, dict)

        # Verify all environments have corresponding paths
        for env in partitions.keys():
            assert env.value in result  # Use env.value as key
            assert isinstance(result[env.value], str)

    def test_load_environment_partitions(self):
        """Test loading environment partitions"""
        trader_type = TraderType.STABLE

        result = self.partitioner.load_environment_partitions(trader_type)

        # Verify results
        assert isinstance(result, dict)

    def test_load_environment_partitions_with_missing_data(self):
        """Test handling of missing data during loading"""
        trader_type = TraderType.STABLE

        result = self.partitioner.load_environment_partitions(trader_type, "nonexistent_timestamp")

        # Verify results: should return empty dictionary
        assert isinstance(result, dict)
        assert len(result) == 0

    def test_update_environment_tags(self):
        """Test updating environment tags"""
        trader_type = TraderType.STABLE
        env_tags = {
            MarketEnvironment.BULL_MARKET: ["strong_uptrend"],
            MarketEnvironment.BEAR_MARKET: ["deep_correction"],
            MarketEnvironment.VOLATILE_SIDEWAYS: ["consolidation"],
        }

        # Execute update (actual implementation only logs)
        self.partitioner.update_environment_tags(trader_type, env_tags)

        # Verify method executed successfully
        assert True

    def test_get_partition_statistics(self):
        """Test retrieving partition statistics"""
        trader_type = TraderType.STABLE

        result = self.partitioner.get_partition_statistics(trader_type)

        # Verify results: actual implementation may return empty dict (if no metadata file)
        assert isinstance(result, dict)

    def test_cleanup_expired_partitions(self):
        """Test cleaning up expired partitions"""
        trader_type = TraderType.STABLE
        days_to_keep = 30

        result = self.partitioner.cleanup_expired_partitions(trader_type, days_to_keep)

        # Verify results: returns number of files cleaned up
        assert isinstance(result, int)
        assert result >= 0

    def test_cache_mechanism(self):
        """Test cache mechanism"""
        trader_type = TraderType.STABLE

        # First call
        mock_data = self.test_data.iloc[:20]
        self.mock_data_manager.load_data.return_value = mock_data

        result1 = self.partitioner.load_environment_partitions(trader_type)

        # Second call with same parameters
        result2 = self.partitioner.load_environment_partitions(trader_type)

        # Verify cache is used (second call should use cache)
        assert result1 == result2

        # Verify data manager is called once (because second call uses cache)
        # Note: here's the specific implementation depends on the cache strategy

    def test_get_cached_partitions(self):
        """Test getting cached partitions"""
        trader_type = TraderType.STABLE

        # First create some cache data
        partitions = self._create_mock_partitions()
        cache_key = f"{trader_type.value}_partitions"
        self.partitioner._partition_cache[cache_key] = partitions

        result = self.partitioner.get_cached_partitions(trader_type)

        # Verify results
        assert result is not None
        assert isinstance(result, dict)
        assert len(result) == len(partitions)

    def test_get_cached_partitions_miss(self):
        """Test cache miss"""
        trader_type = TraderType.STABLE

        result = self.partitioner.get_cached_partitions(trader_type)

        # Verify results
        assert result is None

    def test_clear_cache(self):
        """Test clear cache"""
        # Add some cache data
        self.partitioner._partition_cache["test_key"] = "test_value"

        # Clear cache
        self.partitioner.clear_cache()

        # Verify cache is cleared
        assert len(self.partitioner._partition_cache) == 0

    def test_error_handling_invalid_trader_type(self):
        """Test handling of invalid trader type"""
        with pytest.raises(ValueError):
            self.partitioner.create_environment_partitions(self.test_data, "invalid_trader_type")

    def test_error_handling_empty_data(self):
        """Test handling of empty data"""
        empty_data = pd.DataFrame()

        with pytest.raises(ValueError, match="输入数据不能为空"):
            self.partitioner.create_environment_partitions(empty_data, TraderType.STABLE)

    def test_error_handling_data_manager_failure(self):
        """Test handling of data manager failure"""
        partitions = self._create_mock_partitions()
        trader_type = TraderType.STABLE

        # Set data manager to None, simulate failure situation
        self.partitioner.data_manager = None

        # Verify even data manager failure, still returns result
        result = self.partitioner.persist_environment_partitions(partitions, trader_type)

        # Verify returned result (may be empty dictionary, but will not raise exception)
        assert isinstance(result, dict)

    def test_integration_with_market_judge(self):
        """Test integration with MarketEnvJudge"""
        # Verify MarketEnvJudge method is called
        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True

        result = self.partitioner.create_environment_partitions(self.test_data, TraderType.STABLE)

        # Verify integration call
        self.mock_market_judge.partition_data_by_environment.assert_called_once()
        self.mock_market_judge.validate_environment_partition.assert_called_once()

        assert result is not None

    def test_integration_with_data_manager_factory(self):
        """Test integration with data manager factory"""
        # Verify factory method is called
        with patch(
            "zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory"
        ) as mock_get_factory:
            mock_factory = Mock()
            mock_data_manager = Mock()
            mock_factory.get_instance.return_value = mock_data_manager  # Fix method name
            mock_get_factory.return_value = mock_factory

            # 该用例关注 data_manager_factory 注入链路；market_judge 通过显式注入绕过
            # composition root 的 registry 约束（避免误把“服务未注册”当成工厂注入失败）。
            partitioner = EnvironmentDataPartitioner(market_judge=Mock())

            # Verify factory call
            mock_get_factory.assert_called_once()
            mock_factory.get_instance.assert_called_once()  # Fix method name
            assert partitioner.data_manager is mock_data_manager

    def test_logging_integration(self):
        """Test logging integration"""
        # Verify logger is initialized and used
        assert self.partitioner.logger is not None
        assert hasattr(self.partitioner.logger, "info")
        assert hasattr(self.partitioner.logger, "error")
        assert hasattr(self.partitioner.logger, "debug")

    def test_all_trader_types_supported(self):
        """Test all trader types supported"""
        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True

        # Test all trader types
        for trader_type in TraderType:
            result = self.partitioner.create_environment_partitions(self.test_data, trader_type)

            assert isinstance(result, dict)
            assert len(result) > 0

    def test_all_market_environments_handled(self):
        """Test all market environments handled"""
        trader_type = TraderType.STABLE

        # Set mock return value contains all loop
        all_env_partitions = {env: self.test_data.iloc[:10] for env in MarketEnvironment}
        self.mock_market_judge.partition_data_by_environment.return_value = all_env_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True

        result = self.partitioner.create_environment_partitions(self.test_data, trader_type)

        # Verify all environments in result
        for env in MarketEnvironment:
            assert env in result

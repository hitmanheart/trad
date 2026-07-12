#!/usr/bin/env python3
"""
Market environment functionality contract tests (canonical)

Verify the contract consistency of market environment identification and data partitioning functions.
"""

import inspect

import pandas as pd
import pytest

from share.contracts.market_env_contracts import (
    TraderAdaptationContract,
    build_market_env_axis_probability_read,
)
from share.types.market_environment_types import MarketEnvironment, MarketEnvTraderStyle
from tests.base import BaseTestCase
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


class TestMarketEnvironmentEnumContract:
    """MarketEnvironment enum contract tests"""

    def test_enum_values_consistency(self) -> None:
        """Test enum values consistency"""
        # 目标态：Share 层 MarketEnvironment 是 SSOT。
        # 不强约束枚举总数（允许扩展），但必须包含核心环境且值稳定。
        required = {
            "BULL_MARKET": "bull_market",
            "BEAR_MARKET": "bear_market",
            "HIGH_VOLATILITY": "high_volatility",
            "LOW_VOLATILITY": "low_volatility",
            "NEUTRAL": "neutral",
            "UNKNOWN": "unknown",
        }
        for name, value in required.items():
            env = getattr(MarketEnvironment, name)
            assert env.value == value

        # enum values must be unique
        values = [env.value for env in MarketEnvironment]
        assert len(set(values)) == len(values)

    def test_enum_names_consistency(self) -> None:
        """Test enum names consistency"""
        expected_names = {"BULL_MARKET", "BEAR_MARKET", "HIGH_VOLATILITY", "LOW_VOLATILITY"}
        actual_names = {env.name for env in MarketEnvironment}

        # 必须覆盖核心环境；其他扩展环境允许存在
        assert expected_names.issubset(actual_names)

    def test_enum_completeness(self) -> None:
        """Test enum completeness"""
        # Verify each enum value is a string
        for env in MarketEnvironment:
            assert isinstance(env.value, str), f"Enum value {env.name} should be string type"

    def test_axis_probability_read_splits_direction_and_volatility(self) -> None:
        read = build_market_env_axis_probability_read(
            {
                "trend_down": 0.28,
                "high_volatility": 0.27,
                "trend_up": 0.18,
                "neutral": 0.12,
                "low_volatility": 0.15,
            }
        )

        assert read["probability_market_top1"] == "trend_down"
        assert read["probability_market_top2_margin_scope"] == "legacy_cross_axis_five_label_compatibility"
        assert read["probability_direction_top1"] == "trend_down"
        assert read["probability_volatility_top1"] == "high_volatility"
        assert read["probability_combined_state"] == "trend_down+high_volatility"
        assert read["probability_confidence_semantics"] == "direction_volatility_axis_combined"
        assert float(_require_number(read["probability_combined_confidence"])) == pytest.approx(
            min(
                float(_require_number(read["probability_direction_confidence"])),
                float(_require_number(read["probability_volatility_confidence"])),
            )
        )
        assert float(_require_number(read["probability_combined_margin"])) == pytest.approx(
            min(
                float(_require_number(read["probability_direction_top2_margin"])),
                float(_require_number(read["probability_volatility_top2_margin"])),
            )
        )
        assert float(_require_number(read["probability_volatility_top2_margin"])) > 0.0

    def test_axis_probability_read_accepts_market_environment_keys(self) -> None:
        read = build_market_env_axis_probability_read(
            {
                MarketEnvironment.TREND_DOWN: 0.4,
                MarketEnvironment.HIGH_VOLATILITY: 0.35,
                MarketEnvironment.NEUTRAL: 0.25,
            }
        )

        assert read["probability_direction_top1"] == "trend_down"
        assert read["probability_volatility_top1"] == "high_volatility"


class TestMarketEnvJudgeContract(BaseTestCase):
    """MarketEnvJudgeService contract tests (canonical)"""

    def setup_method(self, method: object | None = None) -> None:
        """Setup before tests"""
        super().setup_method(method)
        self.judge = MarketEnvJudgeService()

    def test_class_exists_and_importable(self) -> None:
        """Test class existence and importability"""
        assert MarketEnvJudgeService is not None
        assert inspect.isclass(MarketEnvJudgeService)

    def test_initialization_contract(self) -> None:
        """Test initialization contract"""
        # Test default initialization
        judge = MarketEnvJudgeService()
        assert judge is not None
        # Canonical service：不再依赖 legacy config_manager 注入，核心 API 必须存在
        assert hasattr(judge, "identify_market_environment")
        assert hasattr(judge, "partition_data_by_environment")
        assert hasattr(judge, "get_environment_features")

    def test_identify_market_environment_signature(self) -> None:
        """Test identify_market_environment method signature"""
        method = MarketEnvJudgeService.identify_market_environment
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "data" in params
        assert "window" in params

        # Verify default parameter
        window_param = sig.parameters["window"]
        assert window_param.default == 20

    def test_identify_market_environment_input_output_contract(self) -> None:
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

    def test_partition_data_by_environment_signature(self) -> None:
        """Test partition_data_by_environment method signature"""
        method = MarketEnvJudgeService.partition_data_by_environment
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "data" in params

    def test_partition_data_by_environment_input_output_contract(self) -> None:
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

    def test_get_environment_features_signature(self) -> None:
        """Test get_environment_features method signature"""
        method = MarketEnvJudgeService.get_environment_features
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "data" in params

    def test_get_environment_features_input_output_contract(self) -> None:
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

    def test_validate_environment_partition_signature(self) -> None:
        """Test validate_environment_partition method signature"""
        method = MarketEnvJudgeService.validate_environment_partition
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "partitions" in params

    def test_get_trader_environment_score_signature(self) -> None:
        """Test get_trader_environment_score method signature"""
        method = MarketEnvJudgeService.get_trader_environment_score
        sig = inspect.signature(method)

        # Verify parameters
        params = list(sig.parameters.keys())
        assert "self" in params
        assert "trader_type" in params
        assert "environment" in params
        assert "timestamp" in params

    def test_get_trader_environment_score_input_output_contract(self) -> None:
        """Test get_trader_environment_score input/output contract"""
        for trader_type in MarketEnvTraderStyle:
            for environment in (
                MarketEnvironment.BULL_MARKET,
                MarketEnvironment.BEAR_MARKET,
                MarketEnvironment.NEUTRAL,
            ):
                result = self.judge.get_trader_environment_score(
                    trader_type=trader_type,
                    environment=environment,
                )

                assert isinstance(result, TraderAdaptationContract)
                assert result.trader_type == trader_type
                assert result.environment == environment
                assert 0.0 <= result.adaptation_score <= 1.0
                assert -1.0 <= result.performance_expectation <= 1.0
                assert 0.0 <= result.recommended_position_size <= 1.0

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

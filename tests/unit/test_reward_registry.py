#!/usr/bin/env python3
"""Reward registry tests."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import get_type_hints

import pytest

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    JsonDict,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
)
from share.types.business_types import TraderType
from zcore.evaluation.reward_registry import (
    RewardFunctionRegistry as RewardRegistry,
)


class MockRewardFunction(IRewardFunction):
    """Mock reward function for testing."""

    def __init__(self, name: str, func: Callable[[Sequence[float]], float]) -> None:
        self._name = name
        self._func = func

    def get_name(self) -> str:
        return self._name

    def get_type(self) -> RewardFunctionType:
        return RewardFunctionType.TOTAL_RETURN

    def is_applicable(self, trader_type: TraderType) -> bool:
        """Check if this function is applicable to the trader type."""
        return True  # For testing, always applicable

    def calculate(self, context: RewardCalculationContext) -> float:
        # Extract returns from historical data for backward compatibility
        historical_data = context.historical_data
        assert historical_data is not None
        raw_returns = historical_data.get("returns", [])
        assert isinstance(raw_returns, list)
        returns = [float(value) for value in raw_returns]
        return self._func(returns)


class TestRewardRegistryBasic:
    """Test basic reward registry functionality."""

    def test_reward_registry_public_payload_annotations_are_narrow(self) -> None:
        assert get_type_hints(RewardRegistry.get_registry_stats)["return"] == JsonDict
        assert get_type_hints(RewardRegistry.calculate_rewards)["data"] == Mapping[str, object]

    def test_register_and_get_function(self) -> None:
        """Test register and get reward function."""
        registry = RewardRegistry()

        # Create a test reward function
        def test_reward(returns: Sequence[float]) -> float:
            return sum(returns) / len(returns) if returns else 0.0

        mock_func = MockRewardFunction("test_reward", test_reward)
        config = RewardFunctionConfig(
            name="test_reward",
            function_type=RewardFunctionType.TOTAL_RETURN,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.STABLE],
            parameters={},
        )

        # Register the function
        registry.register(config, mock_func)

        # Get the function back
        retrieved_func = registry.get_function("test_reward")

        # Verify function retrieval
        assert retrieved_func is mock_func
        assert retrieved_func is not None

        # Test function execution through context
        test_data = [0.01, -0.02, 0.03]
        context = RewardCalculationContext(
            trader_type=TraderType.STABLE,
            performance_metrics={},
            historical_data={"returns": test_data},
            metadata={},
        )
        result = retrieved_func.calculate(context)
        expected = sum(test_data) / len(test_data)
        assert result == expected

    def test_get_nonexistent_function(self) -> None:
        """Test get nonexistent function."""
        registry = RewardRegistry()

        # Try to get nonexistent function
        retrieved_func = registry.get_function("nonexistent")
        assert retrieved_func is None

    def test_list_empty_registry(self) -> None:
        """Test list functions in empty registry."""
        registry = RewardRegistry()

        # List functions in empty registry
        functions = registry.list_functions()
        assert functions == []

    def test_list_functions(self) -> None:
        """Test list registered functions."""
        registry = RewardRegistry()

        # Create test functions
        def func1(returns: Sequence[float]) -> float:
            return 1.0

        def func2(returns: Sequence[float]) -> float:
            return 2.0

        mock_func1 = MockRewardFunction("func1", func1)
        mock_func2 = MockRewardFunction("func2", func2)

        config1 = RewardFunctionConfig(
            name="func1",
            function_type=RewardFunctionType.TOTAL_RETURN,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.STABLE],
            parameters={},
        )

        config2 = RewardFunctionConfig(
            name="func2",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.TREND],
            parameters={},
        )

        # Register functions
        registry.register(config1, mock_func1)
        registry.register(config2, mock_func2)

        # List functions
        functions = registry.list_functions()
        assert len(functions) == 2
        assert "func1" in functions
        assert "func2" in functions

    def test_clear_registry(self) -> None:
        """Test clear registry."""
        registry = RewardRegistry()

        # Register a function
        def test_func(returns: Sequence[float]) -> float:
            return 1.0

        mock_func = MockRewardFunction("test_func", test_func)
        config = RewardFunctionConfig(
            name="test_func",
            function_type=RewardFunctionType.TOTAL_RETURN,
            weight=1.0,
            enabled=True,
            trader_types=[TraderType.STABLE],
            parameters={},
        )

        registry.register(config, mock_func)

        # Verify function is registered
        assert len(registry.list_functions()) == 1

        # Clear registry
        registry.clear()

        # Verify registry is empty
        assert len(registry.list_functions()) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

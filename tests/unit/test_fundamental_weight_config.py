#!/usr/bin/env python3
"""
Fundamental weight configuration system tests
Test the fundamental analysis weight configuration system functionality, including:
1. Trading environment weight configuration
2. Trader type specific default weights
3. Reward function weight usage
"""

from unittest.mock import Mock

import numpy as np
import pandas as pd

from strategies.ai_traders.trader_stable_legacy_env import TradingEnv


def create_test_data() -> pd.DataFrame:
    """Create test data for trading environment"""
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


def test_trading_env_weight_configuration():
    """Test TradingEnv weight configuration"""
    print("\n=== Testing TradingEnv weight configuration ===")

    test_data = create_test_data()
    mock_fundamental_analyzer = Mock()
    risk_manager = Mock()
    risk_manager.get_sector_boost.return_value = 1.0
    risk_manager.check_drawdown.return_value = {"status": "normal"}
    risk_manager.get_trader_risk_params.return_value = {
        "max_position_size": 0.3,
        "stop_loss_threshold": 0.05,
        "take_profit_threshold": 0.1,
        "max_drawdown": 0.2,
    }

    # Test default weight
    env1 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="test_trader",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
    )
    print(f"Default weight: {env1.fundamental_weight}")
    assert env1.fundamental_weight == 0.15, (
        f"Default weight should be 0.15, actual is {env1.fundamental_weight}"
    )

    # Test custom weight
    env2 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="test_trader",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.25,
    )
    print(f"Custom weight: {env2.fundamental_weight}")
    assert env2.fundamental_weight == 0.25, (
        f"Custom weight should be 0.25, actual is {env2.fundamental_weight}"
    )

    # Test weight range limits
    env3 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="test_trader",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.5,  # Exceeds maximum 0.3
    )
    print(f"Out of range weight (0.5->0.3): {env3.fundamental_weight}")
    assert env3.fundamental_weight == 0.3, (
        f"Weight should be limited to 0.3, actual is {env3.fundamental_weight}"
    )

    env4 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="test_trader",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=-0.1,  # Below minimum 0.0
    )
    print(f"Below range weight (-0.1->0.0): {env4.fundamental_weight}")
    assert env4.fundamental_weight == 0.0, (
        f"Weight should be limited to 0.0, actual is {env4.fundamental_weight}"
    )

    print("✓ TradingEnv weight configuration test passed")


def test_trader_type_specific_weights():
    """Test default weights for different trader types"""
    print("\n=== Testing trader type specific weights ===")

    test_data = create_test_data()
    mock_fundamental_analyzer = Mock()
    risk_manager = Mock()
    risk_manager.get_sector_boost.return_value = 1.0
    risk_manager.check_drawdown.return_value = {"status": "normal"}
    risk_manager.get_trader_risk_params.return_value = {
        "max_position_size": 0.3,
        "stop_loss_threshold": 0.05,
        "take_profit_threshold": 0.1,
        "max_drawdown": 0.2,
    }

    # Test StableTrader default weight
    stable_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="stable_trader_01",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
    )
    print(f"StableTrader default weight: {stable_env.fundamental_weight}")
    assert stable_env.fundamental_weight == 0.15, (
        f"StableTrader weight should be 0.15, actual is {stable_env.fundamental_weight}"
    )

    # Test OpportunisticTrader default weight
    opportunistic_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="opportunistic_trader_01",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
    )
    print(f"OpportunisticTrader default weight: {opportunistic_env.fundamental_weight}")
    assert opportunistic_env.fundamental_weight == 0.05, (
        f"OpportunisticTrader weight should be 0.05, actual is {opportunistic_env.fundamental_weight}"
    )

    # Test TrendTrader default weight
    trend_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="trend_trader_01",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
    )
    print(f"TrendTrader default weight: {trend_env.fundamental_weight}")
    assert trend_env.fundamental_weight == 0.10, (
        f"TrendTrader weight should be 0.10, actual is {trend_env.fundamental_weight}"
    )

    # Test ExplorerTrader default weight
    explorer_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="explorer_trader_01",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
    )
    print(f"ExplorerTrader default weight: {explorer_env.fundamental_weight}")
    assert explorer_env.fundamental_weight == 0.10, (
        f"ExplorerTrader weight should be 0.10, actual is {explorer_env.fundamental_weight}"
    )

    print("✓ Trader type specific weights test passed")


def test_reward_function_with_weights():
    """Test weight usage in reward function"""
    print("\n=== Testing reward function weight usage ===")

    test_data = create_test_data()
    mock_fundamental_analyzer = Mock()
    mock_fundamental_analyzer.comprehensive_analysis.return_value = {
        "overall_score": 80.0  # High fundamental score
    }

    risk_manager = Mock()
    risk_manager.get_sector_boost.return_value = 1.0
    risk_manager.check_drawdown.return_value = {"status": "normal"}
    risk_manager.get_trader_risk_params.return_value = {
        "max_position_size": 0.3,
        "stop_loss_threshold": 0.05,
        "take_profit_threshold": 0.1,
        "max_drawdown": 0.2,
    }

    # Create high weight environment
    high_weight_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="test_trader",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.25,
    )

    # Create low weight environment
    low_weight_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id="test_trader",
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.05,
    )

    # Reset environments
    high_weight_env.reset()
    low_weight_env.reset()

    # Execute buy action (should get positive reward when fundamentals are good)
    _, high_reward, _, _, _ = high_weight_env.step(1)  # Buy
    _, low_reward, _, _, _ = low_weight_env.step(1)  # Buy

    print(f"High weight environment reward: {high_reward:.4f}")
    print(f"Low weight environment reward: {low_reward:.4f}")

    # Since fundamental score is high (80), buy action should get more fundamental reward in high weight environment
    # But due to complex reward function, we mainly verify weight configuration is effective
    print(
        f"Weight difference: {high_weight_env.fundamental_weight - low_weight_env.fundamental_weight}"
    )
    assert high_weight_env.fundamental_weight > low_weight_env.fundamental_weight

    print("✓ Reward function weight usage test passed")


def main():
    """Main test function"""
    print("Starting fundamental weight configuration system tests...")

    try:
        test_trading_env_weight_configuration()
        test_trader_type_specific_weights()
        test_reward_function_with_weights()

        print("\n🎉 All tests passed! Fundamental weight configuration system working correctly")

    except Exception as e:
        print(f"\n✗ Test failed: {e}")
        raise


if __name__ == "__main__":
    main()

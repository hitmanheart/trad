from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from strategies.stock_selector import StockSelector


# Mock dependencies
@pytest.fixture
def mock_dependencies():
    with patch("strategies.stock_selector.ConfigManager") as mock_config_manager, patch(
        "strategies.stock_selector.MarketEnvJudge"
    ) as mock_market_judge, patch("strategies.stock_selector.DataLoader") as mock_data_loader, patch(
        "strategies.stock_selector.DataProcessor"
    ) as mock_data_processor, patch("strategies.stock_selector.StockPoolManager") as mock_stock_pool_manager:
        # Mock instances
        mock_config_manager.return_value = MagicMock()
        mock_market_judge.return_value = MagicMock()
        mock_data_loader.get_instance.return_value = MagicMock()
        mock_data_processor.return_value = MagicMock()
        mock_stock_pool_manager.return_value = MagicMock()

        # Mock stock pool
        mock_stock_pool = pd.DataFrame({"ts_code": [f"stock_{i}" for i in range(50)]})
        mock_stock_pool_manager.return_value.get_stock_pool.return_value = mock_stock_pool

        # Mock fundamental data for stable selector
        mock_fundamental_data = pd.DataFrame(
            {
                "ts_code": [f"stock_{i}" for i in range(50)],
                "volatility": np.random.rand(50),
                "liquidity": np.random.rand(50),
                "value_metrics": np.random.rand(50),
                "dividend_yield": np.random.rand(50),
                "debt_to_equity": np.random.rand(50),
            }
        )
        mock_data_loader.get_instance.return_value.get_all_fundamental_data.return_value = mock_fundamental_data

        yield


def test_stock_selector_traditional(mock_dependencies):
    """
    Test traditional stock selection for different trader types.
    """
    config = {
        "use_moe": False,
        "stable_stocks_limit": 10,
        "trend_stocks_limit": 10,
        "opportunistic_stocks_limit": 10,
        "explorer_stocks_sample_size": 20,
    }

    stock_selector = StockSelector(config)
    stock_selector.update_stock_pool()

    dummy_market_data = pd.DataFrame(np.random.rand(100, 4), columns=["open", "high", "low", "close"])

    # Test trend trader
    trend_stocks = stock_selector.select_stocks_for_trader("trend", dummy_market_data)
    assert isinstance(trend_stocks, list)
    assert len(trend_stocks) <= config["trend_stocks_limit"]
    print(f"Selected stocks for Trend Trader: {trend_stocks}")

    # Test stable trader
    stable_stocks = stock_selector.select_stocks_for_trader("stable", dummy_market_data)
    assert isinstance(stable_stocks, list)
    assert len(stable_stocks) <= config["stable_stocks_limit"]
    print(f"Selected stocks for Stable Trader: {stable_stocks}")

    # Test opportunistic trader
    opportunistic_stocks = stock_selector.select_stocks_for_trader("opportunistic", dummy_market_data)
    assert isinstance(opportunistic_stocks, list)
    assert len(opportunistic_stocks) <= config["opportunistic_stocks_limit"]

    # Test explorer trader
    explorer_stocks = stock_selector.select_stocks_for_trader("explorer", dummy_market_data)
    assert isinstance(explorer_stocks, list)
    assert len(explorer_stocks) <= config["explorer_stocks_sample_size"]


def test_stock_selector_moe(mock_dependencies):
    """
    Test MoE based stock selection.
    """
    config_moe = {"use_moe": True}
    stock_selector_moe = StockSelector(config_moe)
    stock_selector_moe.update_stock_pool()

    # Mock the internal MoE selection method to avoid dealing with torch and feature extraction
    with patch.object(stock_selector_moe, "_select_stocks_with_moe") as mock_moe_select:
        mock_moe_select.return_value = {
            "stable": ["stock_1", "stock_5"],
            "trend": ["stock_2", "stock_8"],
            "opportunistic": ["stock_3"],
            "explorer": ["stock_4", "stock_10"],
        }

        dummy_market_data = pd.DataFrame(np.random.rand(100, 4), columns=["open", "high", "low", "close"])

        selections = stock_selector_moe.select_stocks_for_trader("trend", dummy_market_data)

        # The mock returns the full dictionary, and the calling function filters it.
        assert selections == ["stock_2", "stock_8"]
        print(f"MoE Selections for Trend: {selections}")

        # Verify the mock was called
        mock_moe_select.assert_called_once_with(dummy_market_data)

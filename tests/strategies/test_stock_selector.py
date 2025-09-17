from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from strategies.stock_selector import StockSelector


# Mock dependencies
@pytest.fixture
def mock_dependencies():
    with (
        patch("strategies.stock_selector.MarketEnvJudge") as mock_market_judge,
        patch("strategies.stock_selector.DataLoader") as mock_data_loader,
        patch("strategies.stock_selector.DataProcessor") as mock_data_processor,
        patch("strategies.stock_selector.StockPoolManager") as mock_stock_pool_manager,
    ):
        # Mock instances
        mock_market_judge.return_value = MagicMock()
        mock_data_loader.get_instance.return_value = MagicMock()
        mock_data_processor.return_value = MagicMock()
        mock_stock_pool_manager.return_value = MagicMock()

        # Mock stock pool
        mock_stock_pool = pd.DataFrame({"symbol": [f"stock_{i}" for i in range(50)]})
        mock_stock_pool_manager.return_value.get_stock_pool.return_value = mock_stock_pool

        # Mock fundamental data for stable selector
        mock_fundamental_data = pd.DataFrame(
            {
                "symbol": [f"stock_{i}" for i in range(50)],
                "volatility": np.random.rand(50),
                "liquidity": np.random.rand(50),
                "value_metrics": np.random.rand(50),
                "dividend_yield": np.random.rand(50),
                "debt_to_equity": np.random.rand(50),
            }
        )
        mock_data_loader.get_instance.return_value.get_all_fundamental_data.return_value = (
            mock_fundamental_data
        )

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

    # 创建mock配置管理器
    mock_config_manager = MagicMock()
    stock_selector = StockSelector(config, config_manager=mock_config_manager)
    stock_selector.update_stock_pool()

    dummy_market_data = pd.DataFrame(
        np.random.rand(100, 4), columns=["open", "high", "low", "close"]
    )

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
    opportunistic_stocks = stock_selector.select_stocks_for_trader(
        "opportunistic", dummy_market_data
    )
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
    # 创建mock配置管理器
    mock_config_manager = MagicMock()
    stock_selector_moe = StockSelector(config_moe, config_manager=mock_config_manager)
    stock_selector_moe.update_stock_pool()

    # Mock the internal MoE selection method to avoid dealing with torch and feature extraction
    with patch.object(stock_selector_moe, "_select_stocks_with_moe") as mock_moe_select:
        mock_moe_select.return_value = {
            "stable": ["stock_1", "stock_5"],
            "trend": ["stock_2", "stock_8"],
            "opportunistic": ["stock_3"],
            "explorer": ["stock_4", "stock_10"],
        }

        dummy_market_data = pd.DataFrame(
            np.random.rand(100, 4), columns=["open", "high", "low", "close"]
        )

        selections = stock_selector_moe.select_stocks_for_trader("trend", dummy_market_data)

        # The mock returns the full dictionary, and the calling function filters it.
        assert selections == ["stock_2", "stock_8"]
        print(f"MoE Selections for Trend: {selections}")

        # Verify the mock was called
        mock_moe_select.assert_called_once_with(dummy_market_data)


def test_stock_selector_integration_with_new_data_flow(mock_dependencies):
    """
    测试StockSelector与新数据流程的集成
    验证从全量数据->垃圾股过滤->选股官的完整流程
    """
    # 模拟过滤后的基础股票池（已剔除垃圾股）
    filtered_stock_pool = pd.DataFrame(
        {
            "symbol": [f"stock_{i}" for i in range(100)],  # 100只优质股票
            "name": [f"Quality Company {i}" for i in range(100)],
            "market_cap": np.random.uniform(50, 5000, 100),  # 市值范围
            "pe_ratio": np.random.uniform(5, 50, 100),  # PE范围
        }
    )

    config = {
        "use_moe": False,
        "stable_stocks_limit": 20,
        "trend_stocks_limit": 15,
        "opportunistic_stocks_limit": 10,
        "explorer_stocks_sample_size": 30,
    }

    # 创建mock配置管理器
    mock_config_manager = MagicMock()
    stock_selector = StockSelector(config, config_manager=mock_config_manager)
    # 直接设置股票池，模拟新数据流程的结果
    stock_selector.stock_pool = filtered_stock_pool

    # 验证股票池设置
    assert stock_selector.stock_pool is not None
    assert len(stock_selector.stock_pool) == 100
    assert all(stock_selector.stock_pool["symbol"].str.startswith("stock_"))

    dummy_market_data = pd.DataFrame(
        np.random.rand(100, 4), columns=["open", "high", "low", "close"]
    )

    # 测试各类交易员的选股
    stable_stocks = stock_selector.select_stocks_for_trader("stable", dummy_market_data)
    trend_stocks = stock_selector.select_stocks_for_trader("trend", dummy_market_data)
    opportunistic_stocks = stock_selector.select_stocks_for_trader(
        "opportunistic", dummy_market_data
    )
    explorer_stocks = stock_selector.select_stocks_for_trader("explorer", dummy_market_data)

    # 验证选股结果
    assert isinstance(stable_stocks, list)
    assert len(stable_stocks) <= config["stable_stocks_limit"]

    assert isinstance(trend_stocks, list)
    assert len(trend_stocks) <= config["trend_stocks_limit"]

    assert isinstance(opportunistic_stocks, list)
    assert len(opportunistic_stocks) <= config["opportunistic_stocks_limit"]

    assert isinstance(explorer_stocks, list)
    assert len(explorer_stocks) <= config["explorer_stocks_sample_size"]

    # 验证返回的股票都来自于股票池（简化验证）
    all_returned_stocks = stable_stocks + trend_stocks + opportunistic_stocks + explorer_stocks
    stock_pool_symbols = set(filtered_stock_pool["symbol"].values)

    # 检查是否所有返回的股票都在股票池中
    for stock in all_returned_stocks:
        assert stock in stock_pool_symbols, f"Stock {stock} not found in stock pool"

    print(
        f"Integration Test - Stable: {len(stable_stocks)}, Trend: {len(trend_stocks)}, "
        f"Opportunistic: {len(opportunistic_stocks)}, Explorer: {len(explorer_stocks)}"
    )


def test_stock_selector_empty_pool_handling():
    """
    测试StockSelector处理空股票池的情况
    验证在数据流程异常时的容错能力
    """
    with patch("strategies.stock_selector.StockPoolManager") as mock_pool_manager:
        # 模拟空股票池情况
        mock_pool_manager.return_value.get_stock_pool.return_value = pd.DataFrame()

        config = {"use_moe": False}
        # 创建mock配置管理器
        mock_config_manager = MagicMock()
        stock_selector = StockSelector(config, config_manager=mock_config_manager)

        dummy_market_data = pd.DataFrame(
            np.random.rand(10, 4), columns=["open", "high", "low", "close"]
        )

        # 测试空池处理
        result = stock_selector.select_stocks_for_trader("stable", dummy_market_data)
        assert result == []

        result = stock_selector.select_stocks_for_trader("trend", dummy_market_data)
        assert result == []

        print("Empty pool handling test passed")


def test_stock_selector_field_consistency():
    """
    测试StockSelector字段使用的一致性
    确保使用统一的'symbol'字段标准
    """
    with patch("strategies.stock_selector.StockPoolManager") as mock_pool_manager:
        # 确保返回的数据使用'symbol'字段
        test_pool = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "000002.SZ", "600000.SH"],
                "name": ["Test Stock 1", "Test Stock 2", "Test Stock 3"],
            }
        )

        mock_pool_manager.return_value.get_stock_pool.return_value = test_pool

        # 创建mock配置管理器
        mock_config_manager = MagicMock()
        stock_selector = StockSelector(config_manager=mock_config_manager)
        stock_selector.update_stock_pool()

        # 验证字段访问
        assert "symbol" in stock_selector.stock_pool.columns
        symbols = stock_selector.stock_pool["symbol"].tolist()
        assert "000001.SZ" in symbols
        assert "000002.SZ" in symbols
        assert "600000.SH" in symbols

        print("Field consistency test passed")

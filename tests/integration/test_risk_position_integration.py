"""
风控与仓位策略集成测试。
"""

import os

import pandas as pd
import pytest

from config.config_utils import load_config
from core.data.structures import MarketData, Portfolio
from core.position_sizing.sizer_engines import RiskParityPositionSizer


@pytest.fixture(scope="module")
def backtest_config():
    """加载用于测试的回测配置。"""
    config_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        "backtest",
        "configs",
        "backtest_config_ma_strategy.json",
    )
    return load_config(config_path)


@pytest.fixture(scope="module")
def sample_market_data():
    """
    提供一个模拟的市场数据样本，用于测试。
    返回的 DataFrame 格式:
    - Index: DatetimeIndex
    - Columns: MultiIndex (symbol, field)
    """
    dates = pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"])
    symbols = ["AAPL", "GOOG"]
    iterables = [dates, symbols]
    index = pd.MultiIndex.from_product(iterables, names=["date", "symbol"])
    data = {
        "open": [150, 2800, 151, 2810, 150.5, 2820],
        "high": [152, 2820, 153, 2830, 151, 2825],
        "low": [149, 2790, 150, 2800, 149.5, 2805],
        "close": [151, 2810, 152, 2825, 150, 2815],
        "volume": [100000, 50000, 120000, 60000, 110000, 55000],
    }
    df = pd.DataFrame(data, index=index)
    # Unstack 'symbol' level to columns, creating (field, symbol) MultiIndex
    df_unstacked = df.unstack(level="symbol")
    # Swap levels to get (symbol, field) and sort for consistency
    df_swapped = df_unstacked.swaplevel(0, 1, axis=1)
    df_swapped.sort_index(axis=1, level=0, inplace=True)
    return df_swapped


def test_risk_parity_sizer_integration(backtest_config, sample_market_data, mocker):
    """
    测试 RiskParityPositionSizer 在集成环境中的行为。
    """
    # 初始化组件
    initial_capital = backtest_config["backtest"]["initial_capital"]
    active_symbols = ["AAPL", "GOOG"]
    current_time = pd.to_datetime("2023-01-03")

    # 创建 Portfolio 和 MarketData 实例
    market_data_for_test = sample_market_data[sample_market_data.index <= current_time]
    market_data_obj = MarketData(data=market_data_for_test, price_field="close")

    mock_portfolio = mocker.MagicMock(spec=Portfolio)
    mock_portfolio.decision_value = initial_capital

    # 创建一个sizer实例
    sizer = RiskParityPositionSizer(lookback_days=3, price_field="close")

    # 调用sizer来计算目标仓位
    target_positions = sizer.calculate_target_positions(
        portfolio=mock_portfolio, market_data=market_data_obj, active_symbols=active_symbols
    )

    # 断言
    assert target_positions is not None
    assert isinstance(target_positions, dict)
    assert set(target_positions.keys()) == set(active_symbols)

    # 风险平价的核心断言：波动率更高的资产应该有更低的权重（和头寸）
    # 在我们的样本数据中，GOOG的价格远高于AAPL，其价格变化也更大，因此其波动性会更大
    # 我们期望 AAPL 的目标头寸数量 > GOOG 的目标头寸数量
    assert target_positions["AAPL"] > target_positions["GOOG"]

    # 验证总投资组合价值是否接近初始资本（允许有小的偏差）
    prices_on_date = market_data_obj.get_snapshot(current_time)
    total_value = sum(
        target_positions[sym] * prices_on_date[sym]["close"] for sym in active_symbols
    )
    assert initial_capital * 0.95 < total_value <= initial_capital

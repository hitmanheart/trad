"""
文件路径：tests/zservices/autogen/test_generator_seed_reproducibility.py
文件名：test_generator_seed_reproducibility.py
主要功能/职责：防回归——zservices.autogen 策略生成器在提供 seed 时应可复现（同输入同输出）。
"""

from __future__ import annotations

import pytest

from zservices.autogen.generator import StrategyGenerator
from zservices.autogen.search_space import IndicatorSpace, ParameterSpace, StrategySearchSpace


@pytest.fixture
def zservices_search_space() -> StrategySearchSpace:
    return StrategySearchSpace(
        entry_signals=[
            IndicatorSpace(
                name="SMA",
                indicator_class="indicators.sma.SMA",
                parameters=[ParameterSpace(name="window", param_type="int", range=[5, 10, 20])],
            ),
            IndicatorSpace(
                name="RSI",
                indicator_class="indicators.rsi.RSI",
                parameters=[ParameterSpace(name="period", param_type="int", range=[14, 21, 28])],
            ),
        ],
        exit_signals=[
            IndicatorSpace(
                name="SMA",
                indicator_class="indicators.sma.SMA",
                parameters=[ParameterSpace(name="window", param_type="int", range=[5, 10, 20])],
            ),
        ],
        stop_loss_rules=[],
        take_profit_rules=[],
    )


def test_zservices_generator_reproducible_with_seed(
    zservices_search_space: StrategySearchSpace,
) -> None:
    # symbols 必须显式提供，避免生产链路默认使用演示 tickers 造成假能力。
    g1 = StrategyGenerator(search_space=zservices_search_space, symbols=["AAPL", "GOOG"], seed=123)
    g2 = StrategyGenerator(search_space=zservices_search_space, symbols=["AAPL", "GOOG"], seed=123)

    s1 = g1.generate("seed_case_1")
    s2 = g2.generate("seed_case_1")

    assert s1.parameters == s2.parameters

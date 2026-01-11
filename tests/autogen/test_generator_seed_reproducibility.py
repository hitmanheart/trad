"""
文件路径：tests/autogen/test_generator_seed_reproducibility.py
文件名：test_generator_seed_reproducibility.py
主要功能/职责：防回归——autogen 策略生成器在提供 seed 时应可复现（同输入同输出）。
"""

from __future__ import annotations

import pytest

from autogen.generator import StrategyGenerator as LegacyStrategyGenerator
from autogen.search_space import IndicatorSpace, ParameterSpace, StrategySearchSpace
from zservices.autogen.generator import StrategyGenerator as ZservicesStrategyGenerator
from zservices.autogen.search_space import (
    IndicatorSpace as ZIndicatorSpace,
    ParameterSpace as ZParameterSpace,
    StrategySearchSpace as ZStrategySearchSpace,
)


@pytest.fixture
def legacy_search_space() -> StrategySearchSpace:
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


@pytest.fixture
def zservices_search_space() -> ZStrategySearchSpace:
    return ZStrategySearchSpace(
        entry_signals=[
            ZIndicatorSpace(
                name="SMA",
                indicator_class="indicators.sma.SMA",
                parameters=[ZParameterSpace(name="window", param_type="int", range=[5, 10, 20])],
            ),
            ZIndicatorSpace(
                name="RSI",
                indicator_class="indicators.rsi.RSI",
                parameters=[ZParameterSpace(name="period", param_type="int", range=[14, 21, 28])],
            ),
        ],
        exit_signals=[
            ZIndicatorSpace(
                name="SMA",
                indicator_class="indicators.sma.SMA",
                parameters=[ZParameterSpace(name="window", param_type="int", range=[5, 10, 20])],
            ),
        ],
        stop_loss_rules=[],
        take_profit_rules=[],
    )


def test_legacy_generator_reproducible_with_seed(legacy_search_space: StrategySearchSpace) -> None:
    g1 = LegacyStrategyGenerator(search_space=legacy_search_space, seed=123)
    g2 = LegacyStrategyGenerator(search_space=legacy_search_space, seed=123)

    s1 = g1.generate("seed_case_1")
    s2 = g2.generate("seed_case_1")

    assert s1.parameters == s2.parameters


def test_zservices_generator_reproducible_with_seed(
    zservices_search_space: ZStrategySearchSpace,
) -> None:
    g1 = ZservicesStrategyGenerator(search_space=zservices_search_space, seed=123)
    g2 = ZservicesStrategyGenerator(search_space=zservices_search_space, seed=123)

    s1 = g1.generate("seed_case_1")
    s2 = g2.generate("seed_case_1")

    assert s1.parameters == s2.parameters

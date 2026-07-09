"""
SSOT reward function unit tests

These tests validate the current reward function contract used by `zcore.evaluation`:
- `RewardCalculationContext(trader_type, performance_metrics, historical_data, metadata)`
- reward functions return a normalized `float` reward.
"""

import math
from collections.abc import Mapping
from typing import get_type_hints

import pytest

from share.contracts.reward_function_contracts import JsonDict, RewardCalculationContext
from share.types.business_types import TraderType
from zcore.evaluation.reward_functions import (
    MaxDrawdownPenalty,
    ProfitFactorReward,
    RiskAdjustedReturnReward,
    SharpeRatioReward,
    VolatilityPenaltyReward,
    WinRateReward,
)


def test_base_reward_function_payload_annotations_are_narrow() -> None:
    hints = get_type_hints(SharpeRatioReward._get_metric)

    assert hints["metrics"] == Mapping[str, object]
    assert JsonDict == dict[str, object]


def test_sharpe_ratio_reward_uses_precomputed_metric() -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"sharpe_ratio": 1.0},
        historical_data={},
        metadata={},
    )
    reward = SharpeRatioReward(risk_free_rate=0.02).calculate(context)
    assert 0.0 < reward < 1.0
    # sigmoid(1.0) ~ 0.731
    assert abs(reward - (1.0 / (1.0 + math.exp(-1.0)))) < 1e-6


def test_profit_factor_reward_normalization() -> None:
    # profit_factor = gross_profit / abs(gross_loss) = 4.125 -> capped at 1.0 after log normalization
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"gross_profit": 0.33, "gross_loss": -0.08},
        historical_data={},
        metadata={},
    )
    reward = ProfitFactorReward().calculate(context)
    assert reward == 1.0


def test_profit_factor_reward_handles_no_losses() -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"gross_profit": 1.0, "gross_loss": 0.0},
        historical_data={},
        metadata={},
    )
    reward = ProfitFactorReward().calculate(context)
    assert reward == 1.0


def test_win_rate_reward_clamps_to_unit_interval() -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"win_rate": 1.2},
        historical_data={},
        metadata={},
    )
    assert WinRateReward().calculate(context) == 1.0


def test_max_drawdown_penalty_rewards_small_drawdown() -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"max_drawdown": 0.05},
        historical_data={},
        metadata={},
    )
    assert MaxDrawdownPenalty(max_acceptable_drawdown=0.2).calculate(context) == 1.0


def test_max_drawdown_penalty_penalizes_large_drawdown() -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"max_drawdown": 0.4},
        historical_data={},
        metadata={},
    )
    reward = MaxDrawdownPenalty(max_acceptable_drawdown=0.2).calculate(context)
    assert 0.0 <= reward < 1.0


@pytest.mark.parametrize("volatility,target,expected", [(0.1, 0.15, 1.0), (0.3, 0.15, 0.5)])
def test_volatility_penalty_reward(volatility: float, target: float, expected: float) -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"volatility": volatility},
        historical_data={},
        metadata={},
    )
    reward = VolatilityPenaltyReward(target_volatility=target).calculate(context)
    assert abs(reward - expected) < 1e-6


def test_risk_adjusted_return_reward_uses_returns_and_volatility() -> None:
    context = RewardCalculationContext(
        trader_type=TraderType.STABLE,
        performance_metrics={"returns": 0.1, "volatility": 0.2},
        historical_data={},
        metadata={},
    )
    reward = RiskAdjustedReturnReward(risk_penalty_factor=0.5).calculate(context)
    assert 0.0 <= reward <= 1.0

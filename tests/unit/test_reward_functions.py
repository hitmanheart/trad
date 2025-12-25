# ruff: noqa: E402
"""
Reward function unit tests

Test normal branches, exception branches and boundary inputs for each reward function.
Ensure all reward functions work correctly in various situations.
"""

import pytest

# NOTE:
# This module was written for an older RewardCalculationContext + reward function API
# (e.g. context.returns/prices/volumes and config-driven constructors returning RewardResult).
# The current SSOT reward system in `zcore.evaluation` uses:
# - `RewardCalculationContext(trader_type, performance_metrics, historical_data, metadata)`
# - reward functions with parameter-based constructors returning `float`
#
# To keep pytest.safe.ini unblocked while retaining coverage, these legacy tests are skipped
# and replaced by `tests/unit/test_reward_functions_ssot.py`.
pytest.skip(
    "Legacy reward function tests; replaced by SSOT-aligned tests.", allow_module_level=True
)

import numpy as np

from share.contracts.reward_function_contracts import (
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)
from share.types.business_types import TraderType
from zcore.evaluation import (
    BaseRewardFunction,
    MaxDrawdownPenalty,
    ProfitFactorReward,
    RiskAdjustedReturnReward,
    SharpeRatioReward,
    TraderTypeSpecificReward,
    VolatilityPenaltyReward,
    WinRateReward,
)


class TestBaseRewardFunction:
    """BaseRewardFunction base class tests"""

    def test_base_reward_function_initialization(self):
        """Test basic reward function initialization"""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={"test_param": "value"},
        )

        base_reward = BaseRewardFunction(config)

        assert base_reward.config == config
        assert base_reward.get_config() == config

    def test_base_reward_function_validate_context_normal(self):
        """Test basic validation context - normal case"""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        base_reward = BaseRewardFunction(config)

        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, -0.02, 0.06],
            prices=[100, 105, 108, 116, 114, 121],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        # Should not raise exception
        base_reward._validate_context(context)

    def test_base_reward_function_validate_context_empty_returns(self):
        """Test validation context with empty returns"""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        base_reward = BaseRewardFunction(config)

        context = RewardCalculationContext(
            returns=[],
            prices=[100],
            volumes=[1000],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        try:
            base_reward._validate_context(context)
            raise AssertionError("Should raise ValueError for empty returns")
        except ValueError as e:
            assert "returns cannot be empty" in str(e)

    def test_base_reward_function_validate_context_mismatched_lengths(self):
        """Test validation context with mismatched data lengths"""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        base_reward = BaseRewardFunction(config)

        context = RewardCalculationContext(
            returns=[0.05, 0.03],
            prices=[100, 105, 108],  # Different length
            volumes=[1000, 1100],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        try:
            base_reward._validate_context(context)
            raise AssertionError("Should raise ValueError for mismatched lengths")
        except ValueError as e:
            assert "length mismatch" in str(e).lower()


class TestSharpeRatioReward:
    """Sharpe Ratio reward function tests"""

    def test_sharpe_ratio_calculation_normal(self):
        """Test normal Sharpe ratio calculation"""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, -0.02, 0.06],
            prices=[100, 105, 108, 116, 114, 121],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        reward_func = SharpeRatioReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.confidence >= 0.0
        assert result.confidence <= 1.0

        # Manual calculation verification
        returns_array = np.array(context.returns)
        excess_returns = returns_array - context.risk_free_rate
        expected_sharpe = np.mean(excess_returns) / np.std(excess_returns, ddof=1)

        np.testing.assert_almost_equal(result.value, expected_sharpe, decimal=6)

    def test_sharpe_ratio_zero_std(self):
        """Test Sharpe ratio with zero standard deviation"""
        context = RewardCalculationContext(
            returns=[0.05, 0.05, 0.05, 0.05, 0.05],  # Constant returns
            prices=[100, 105, 110, 115, 120, 125],
            volumes=[1000, 1000, 1000, 1000, 1000, 1000],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_sharpe_zero_std",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        reward_func = SharpeRatioReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # Should handle zero std gracefully
        assert not np.isnan(result.value)
        assert not np.isinf(result.value)

    def test_sharpe_ratio_negative_returns(self):
        """Test Sharpe ratio with negative returns"""
        context = RewardCalculationContext(
            returns=[-0.05, -0.03, -0.08, -0.02, -0.06],
            prices=[100, 95, 92, 85, 83, 78],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_sharpe_negative",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        reward_func = SharpeRatioReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value < 0  # Should be negative for negative returns


class TestMaxDrawdownPenalty:
    """Maximum drawdown penalty function tests"""

    def test_max_drawdown_calculation_normal(self):
        """Test normal maximum drawdown calculation"""
        context = RewardCalculationContext(
            returns=[0.05, -0.03, 0.08, -0.12, 0.06],
            prices=[100, 105, 102, 110, 97, 103],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN_PENALTY,
            weight=1.0,
            parameters={"penalty_factor": 2.0},
        )

        reward_func = MaxDrawdownPenalty(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value <= 0  # Penalty should be negative or zero

    def test_max_drawdown_no_drawdown(self):
        """Test maximum drawdown with no drawdown"""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, 0.02, 0.06],  # All positive
            prices=[100, 105, 108, 116, 118, 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_no_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN_PENALTY,
            weight=1.0,
            parameters={"penalty_factor": 2.0},
        )

        reward_func = MaxDrawdownPenalty(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value == 0.0  # No penalty for no drawdown

    def test_max_drawdown_severe_drawdown(self):
        """Test maximum drawdown with severe drawdown"""
        context = RewardCalculationContext(
            returns=[0.05, -0.50, -0.30, 0.10, 0.05],  # Severe drawdown
            prices=[100, 105, 52, 36, 40, 42],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_severe_drawdown",
            function_type=RewardFunctionType.MAX_DRAWDOWN_PENALTY,
            weight=1.0,
            parameters={"penalty_factor": 2.0},
        )

        reward_func = MaxDrawdownPenalty(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value < -1.0  # Severe penalty for severe drawdown


class TestWinRateReward:
    """Win rate reward function tests"""

    def test_win_rate_calculation_normal(self):
        """Test normal win rate calculation"""
        context = RewardCalculationContext(
            returns=[0.05, -0.03, 0.08, -0.02, 0.06],  # 3 wins, 2 losses
            prices=[100, 105, 102, 110, 108, 114],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_win_rate",
            function_type=RewardFunctionType.WIN_RATE,
            weight=1.0,
            parameters={},
        )

        reward_func = WinRateReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert 0.0 <= result.value <= 1.0

        # Expected win rate: 3/5 = 0.6
        expected_win_rate = 3.0 / 5.0
        np.testing.assert_almost_equal(result.value, expected_win_rate, decimal=6)

    def test_win_rate_all_wins(self):
        """Test win rate with all winning trades"""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, 0.02, 0.06],  # All positive
            prices=[100, 105, 108, 116, 118, 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_all_wins",
            function_type=RewardFunctionType.WIN_RATE,
            weight=1.0,
            parameters={},
        )

        reward_func = WinRateReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value == 1.0  # 100% win rate

    def test_win_rate_all_losses(self):
        """Test win rate with all losing trades"""
        context = RewardCalculationContext(
            returns=[-0.05, -0.03, -0.08, -0.02, -0.06],  # All negative
            prices=[100, 95, 92, 85, 83, 78],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_all_losses",
            function_type=RewardFunctionType.WIN_RATE,
            weight=1.0,
            parameters={},
        )

        reward_func = WinRateReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value == 0.0  # 0% win rate


class TestProfitFactorReward:
    """Profit factor reward function tests"""

    def test_profit_factor_calculation_normal(self):
        """Test normal profit factor calculation"""
        context = RewardCalculationContext(
            returns=[0.10, -0.05, 0.15, -0.03, 0.08],  # Gross profit: 0.33, Gross loss: 0.08
            prices=[100, 110, 105, 120, 117, 126],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_profit_factor",
            function_type=RewardFunctionType.PROFIT_FACTOR,
            weight=1.0,
            parameters={},
        )

        reward_func = ProfitFactorReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value > 0  # Profit factor should be positive

        # Expected profit factor: 0.33 / 0.08 = 4.125
        expected_pf = 0.33 / 0.08
        np.testing.assert_almost_equal(result.value, expected_pf, decimal=6)

    def test_profit_factor_no_losses(self):
        """Test profit factor with no losses"""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, 0.02, 0.06],  # All positive
            prices=[100, 105, 108, 116, 118, 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_no_losses",
            function_type=RewardFunctionType.PROFIT_FACTOR,
            weight=1.0,
            parameters={},
        )

        reward_func = ProfitFactorReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # Should handle no losses gracefully (infinite profit factor)
        assert result.value > 100  # Very high profit factor

    def test_profit_factor_no_profits(self):
        """Test profit factor with no profits"""
        context = RewardCalculationContext(
            returns=[-0.05, -0.03, -0.08, -0.02, -0.06],  # All negative
            prices=[100, 95, 92, 85, 83, 78],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_no_profits",
            function_type=RewardFunctionType.PROFIT_FACTOR,
            weight=1.0,
            parameters={},
        )

        reward_func = ProfitFactorReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value == 0.0  # No profits means profit factor is 0


class TestVolatilityPenaltyReward:
    """Volatility penalty reward function tests"""

    def test_volatility_penalty_calculation_normal(self):
        """Test normal volatility penalty calculation"""
        context = RewardCalculationContext(
            returns=[0.05, -0.03, 0.08, -0.02, 0.06],
            prices=[100, 105, 102, 110, 108, 114],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_volatility_penalty",
            function_type=RewardFunctionType.VOLATILITY_PENALTY,
            weight=1.0,
            parameters={"penalty_factor": 1.5},
        )

        reward_func = VolatilityPenaltyReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value <= 0  # Penalty should be negative or zero

    def test_volatility_penalty_low_volatility(self):
        """Test volatility penalty with low volatility"""
        context = RewardCalculationContext(
            returns=[0.01, 0.01, 0.01, 0.01, 0.01],  # Low volatility
            prices=[100, 101, 102, 103, 104, 105],
            volumes=[1000, 1000, 1000, 1000, 1000, 1000],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_low_volatility",
            function_type=RewardFunctionType.VOLATILITY_PENALTY,
            weight=1.0,
            parameters={"penalty_factor": 1.5},
        )

        reward_func = VolatilityPenaltyReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # Low volatility should result in small penalty
        assert result.value >= -0.1

    def test_volatility_penalty_high_volatility(self):
        """Test volatility penalty with high volatility"""
        context = RewardCalculationContext(
            returns=[0.20, -0.15, 0.25, -0.18, 0.22],  # High volatility
            prices=[100, 120, 102, 128, 105, 128],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_high_volatility",
            function_type=RewardFunctionType.VOLATILITY_PENALTY,
            weight=1.0,
            parameters={"penalty_factor": 1.5},
        )

        reward_func = VolatilityPenaltyReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # High volatility should result in larger penalty
        assert result.value < -0.1


class TestRiskAdjustedReturnReward:
    """Risk-adjusted return reward function tests"""

    def test_risk_adjusted_return_calculation_normal(self):
        """Test normal risk-adjusted return calculation"""
        context = RewardCalculationContext(
            returns=[0.05, -0.03, 0.08, -0.02, 0.06],
            prices=[100, 105, 102, 110, 108, 114],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_risk_adjusted",
            function_type=RewardFunctionType.RISK_ADJUSTED_RETURN,
            weight=1.0,
            parameters={"risk_factor": 1.2},
        )

        reward_func = RiskAdjustedReturnReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.confidence >= 0.0

    def test_risk_adjusted_return_high_risk(self):
        """Test risk-adjusted return with high risk factor"""
        context = RewardCalculationContext(
            returns=[0.05, -0.03, 0.08, -0.02, 0.06],
            prices=[100, 105, 102, 110, 108, 114],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_high_risk",
            function_type=RewardFunctionType.RISK_ADJUSTED_RETURN,
            weight=1.0,
            parameters={"risk_factor": 3.0},
        )

        reward_func = RiskAdjustedReturnReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # Higher risk factor should reduce the reward
        assert result.value < 0.1


class TestTraderTypeSpecificReward:
    """Trader type specific reward function tests"""

    def test_trader_type_specific_stable(self):
        """Test trader type specific reward for stable trader"""
        context = RewardCalculationContext(
            returns=[0.02, 0.01, 0.03, 0.01, 0.02],  # Stable returns
            prices=[100, 102, 103, 106, 107, 109],
            volumes=[1000, 1000, 1000, 1000, 1000, 1000],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_stable_trader",
            function_type=RewardFunctionType.TRADER_TYPE_SPECIFIC,
            weight=1.0,
            parameters={"stable_bonus": 1.5, "aggressive_penalty": 0.8},
        )

        reward_func = TraderTypeSpecificReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value > 0  # Should get bonus for stable trading

    def test_trader_type_specific_aggressive(self):
        """Test trader type specific reward for aggressive trader"""
        context = RewardCalculationContext(
            returns=[0.15, -0.10, 0.20, -0.08, 0.12],  # Aggressive returns
            prices=[100, 115, 104, 124, 114, 128],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.AGGRESSIVE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_aggressive_trader",
            function_type=RewardFunctionType.TRADER_TYPE_SPECIFIC,
            weight=1.0,
            parameters={"stable_bonus": 1.5, "aggressive_penalty": 0.8},
        )

        reward_func = TraderTypeSpecificReward(config)
        result = reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # Aggressive trader might get penalty depending on implementation


class TestEdgeCases:
    """Edge case tests for all reward functions"""

    def test_single_return_handling(self):
        """Test handling of single return value"""
        context = RewardCalculationContext(
            returns=[0.05],
            prices=[100, 105],
            volumes=[1000, 1100],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_single_return",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        reward_func = SharpeRatioReward(config)

        # Should handle single return gracefully
        result = reward_func.calculate(context)
        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)

    def test_nan_and_inf_handling(self):
        """Test NaN and infinity value handling"""
        context = RewardCalculationContext(
            returns=[0.05, float("nan"), 0.08, float("inf"), -float("inf")],
            prices=[100, 105, float("nan"), 116, float("inf"), 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_sharpe_nan",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        reward_func = SharpeRatioReward(config)

        # Should handle abnormal values without crashing
        result = reward_func.calculate(context)
        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert not np.isnan(result.value)
        assert not np.isinf(result.value)

    def test_extreme_values_handling(self):
        """Test extreme value handling"""
        context = RewardCalculationContext(
            returns=[1000.0, -999.0, 500.0, -800.0, 300.0],  # Extreme returns
            prices=[100, 100100, 101, 50601, 10120, 13436],
            volumes=[1, 1000000, 1, 2000000, 1, 1],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        config = RewardFunctionConfig(
            name="test_extreme",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        reward_func = SharpeRatioReward(config)

        result = reward_func.calculate(context)
        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        # Extreme values should be handled reasonably, not produce NaN or infinity
        assert not np.isnan(result.value)
        assert not np.isinf(result.value)

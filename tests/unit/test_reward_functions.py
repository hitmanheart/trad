"""
奖励函数单元测试

测试各个奖励函数的正常分支、异常分支和边界输入�?确保所有奖励函数在各种情况下都能正确工作�?"""

import numpy as np

from contracts.reward_function_contracts import (
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
    RewardResult,
)
from zcore.enums import TraderType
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
    """BaseRewardFunction基类测试"""

    def test_base_reward_function_initialization(self):
        """测试基础奖励函数初始�?""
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
        """测试基础验证上下�?- 正常情况"""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        base_reward = BaseRewardFunction(config)

        # 正常上下�?        context = RewardCalculationContext(
            returns=[0.01, 0.02, -0.01, 0.03],
            prices=[100, 101, 102, 101, 104],
            volumes=[1000, 1100, 900, 1200, 1050],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        assert base_reward.validate_context(context) is True

    def test_base_reward_function_validate_context_empty_returns(self):
        """测试基础验证上下�?- 空收益列�?""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        base_reward = BaseRewardFunction(config)

        # 空收益列�?        context = RewardCalculationContext(
            returns=[],
            prices=[100, 101, 102, 101, 104],
            volumes=[1000, 1100, 900, 1200, 1050],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        assert base_reward.validate_context(context) is False

    def test_base_reward_function_validate_context_none_trader_type(self):
        """测试基础验证上下�?- None交易者类�?""
        config = RewardFunctionConfig(
            name="test_base",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )

        base_reward = BaseRewardFunction(config)

        # None交易者类�?        context = RewardCalculationContext(
            returns=[0.01, 0.02, -0.01, 0.03],
            prices=[100, 101, 102, 101, 104],
            volumes=[1000, 1100, 900, 1200, 1050],
            trader_type=None,
            risk_free_rate=0.02,
            metadata={},
        )

        assert base_reward.validate_context(context) is False


class TestSharpeRatioReward:
    """夏普比率奖励函数测试"""

    def setup_method(self):
        """测试设置"""
        self.config = RewardFunctionConfig(
            name="sharpe_ratio",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={"risk_free_rate": 0.02},
        )
        self.reward_func = SharpeRatioReward(self.config)

    def test_sharpe_ratio_normal_calculation(self):
        """测试夏普比率正常计算"""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, -0.02, 0.06],
            prices=[100, 105, 108, 116, 114, 121],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.confidence > 0.0
        assert "sharpe_ratio" in result.components

        # 验证夏普比率计算逻辑
        expected_mean = np.mean(context.returns)
        expected_std = np.std(context.returns)
        expected_sharpe = (expected_mean - context.risk_free_rate) / expected_std

        assert abs(result.components["sharpe_ratio"] - expected_sharpe) < 1e-6

    def test_sharpe_ratio_zero_std_deviation(self):
        """测试夏普比率零标准差情况"""
        context = RewardCalculationContext(
            returns=[0.05, 0.05, 0.05, 0.05, 0.05],  # 相同收益
            prices=[100, 105, 110, 115, 120, 125],
            volumes=[1000, 1000, 1000, 1000, 1000, 1000],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        # 零标准差时应返回合理的默认�?        assert result.value == 0.0
        assert result.confidence == 0.0

    def test_sharpe_ratio_single_return(self):
        """测试夏普比率单个收益情况"""
        context = RewardCalculationContext(
            returns=[0.05],
            prices=[100, 105],
            volumes=[1000, 1100],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        # 单个收益时标准差�?，应返回默认�?        assert result.value == 0.0
        assert result.confidence == 0.0

    def test_sharpe_ratio_negative_returns(self):
        """测试夏普比率负收益情�?""
        context = RewardCalculationContext(
            returns=[-0.02, -0.01, -0.03, -0.01, -0.02],
            prices=[100, 98, 97, 94, 93, 91],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value < 0.0  # 负收益应产生负的夏普比率
        assert result.confidence > 0.0


class TestMaxDrawdownPenalty:
    """最大回撤惩罚函数测�?""

    def setup_method(self):
        """测试设置"""
        self.config = RewardFunctionConfig(
            name="max_drawdown_penalty",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            weight=1.0,
            parameters={},
        )
        self.reward_func = MaxDrawdownPenalty(self.config)

    def test_max_drawdown_normal_calculation(self):
        """测试最大回撤正常计�?""
        context = RewardCalculationContext(
            returns=[0.05, -0.03, 0.08, -0.10, 0.06],
            prices=[100, 105, 102, 110, 99, 105],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value <= 0.0  # 回撤惩罚应为负值或�?        assert result.confidence > 0.0
        assert "max_drawdown" in result.components

    def test_max_drawdown_no_drawdown(self):
        """测试无回撤情�?""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, 0.02, 0.06],  # 全部正收�?            prices=[100, 105, 108, 116, 118, 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value == 0.0  # 无回撤时惩罚�?
        assert result.confidence > 0.0

    def test_max_drawdown_extreme_drawdown(self):
        """测试极端回撤情况"""
        context = RewardCalculationContext(
            returns=[0.05, -0.50, -0.30, 0.10, 0.05],  # 极大回撤
            prices=[100, 105, 52.5, 36.75, 40.425, 42.44],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value < -0.5  # 极大回撤应产生很大的负惩�?        assert result.confidence > 0.0


class TestRiskAdjustedReturnReward:
    """风险调整收益奖励函数测试"""

    def setup_method(self):
        """测试设置"""
        self.config = RewardFunctionConfig(
            name="risk_adjusted_return",
            function_type=RewardFunctionType.RISK_ADJUSTED_RETURN,
            weight=1.0,
            parameters={"risk_free_rate": 0.02},
        )
        self.reward_func = RiskAdjustedReturnReward(self.config)

    def test_risk_adjusted_return_normal_calculation(self):
        """测试风险调整收益正常计算"""
        context = RewardCalculationContext(
            returns=[0.08, 0.05, 0.12, 0.03, 0.09],
            prices=[100, 108, 113, 127, 131, 143],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.confidence > 0.0
        assert "risk_adjusted_return" in result.components

        # 验证风险调整收益计算
        expected_mean = np.mean(context.returns)
        expected_std = np.std(context.returns)
        expected_risk_adjusted = (expected_mean - context.risk_free_rate) / expected_std

        assert abs(result.components["risk_adjusted_return"] - expected_risk_adjusted) < 1e-6

    def test_risk_adjusted_return_below_risk_free_rate(self):
        """测试收益低于无风险利率情�?""
        context = RewardCalculationContext(
            returns=[0.01, 0.005, 0.015, 0.008, 0.012],  # 平均收益低于无风险利�?            prices=[100, 101, 101.5, 103, 103.8, 105],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value < 0.0  # 低于无风险利率应为负�?        assert result.confidence > 0.0


class TestProfitFactorReward:
    """盈利因子奖励函数测试"""

    def setup_method(self):
        """测试设置"""
        self.config = RewardFunctionConfig(
            name="profit_factor",
            function_type=RewardFunctionType.PROFIT_FACTOR,
            weight=1.0,
            parameters={},
        )
        self.reward_func = ProfitFactorReward(self.config)

    def test_profit_factor_normal_calculation(self):
        """测试盈利因子正常计算"""
        context = RewardCalculationContext(
            returns=[0.05, -0.02, 0.08, -0.03, 0.06, -0.01],
            prices=[100, 105, 103, 111, 108, 114, 113],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert result.value > 0.0  # 盈利因子应为正�?        assert result.confidence > 0.0
        assert "profit_factor" in result.components

        # 验证盈利因子计算
        positive_returns = [r for r in context.returns if r > 0]
        negative_returns = [abs(r) for r in context.returns if r < 0]

        total_profit = sum(positive_returns)
        total_loss = sum(negative_returns)

        if total_loss > 0:
            expected_profit_factor = total_profit / total_loss
            assert abs(result.components["profit_factor"] - expected_profit_factor) < 1e-6

    def test_profit_factor_no_losses(self):
        """测试无亏损情�?""
        context = RewardCalculationContext(
            returns=[0.05, 0.02, 0.08, 0.03, 0.06, 0.01],  # 全部正收�?            prices=[100, 105, 107, 115, 119, 126, 127],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value > 0.0  # 无亏损时应返回高�?        assert result.confidence > 0.0

    def test_profit_factor_no_profits(self):
        """测试无盈利情�?""
        context = RewardCalculationContext(
            returns=[-0.05, -0.02, -0.08, -0.03, -0.06, -0.01],  # 全部负收�?            prices=[100, 95, 93, 85, 82, 77, 76],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value == 0.0  # 无盈利时盈利因子�?
        assert result.confidence > 0.0


class TestWinRateReward:
    """胜率奖励函数测试"""

    def setup_method(self):
        """测试设置"""
        self.config = RewardFunctionConfig(
            name="win_rate", function_type=RewardFunctionType.WIN_RATE, weight=1.0, parameters={}
        )
        self.reward_func = WinRateReward(self.config)

    def test_win_rate_normal_calculation(self):
        """测试胜率正常计算"""
        context = RewardCalculationContext(
            returns=[0.05, -0.02, 0.08, -0.03, 0.06, -0.01, 0.04],
            prices=[100, 105, 103, 111, 108, 114, 113, 117],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020, 1080],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert 0.0 <= result.value <= 1.0  # 胜率应在0-1之间
        assert result.confidence > 0.0
        assert "win_rate" in result.components

        # 验证胜率计算
        winning_trades = sum(1 for r in context.returns if r > 0)
        total_trades = len(context.returns)
        expected_win_rate = winning_trades / total_trades

        assert abs(result.components["win_rate"] - expected_win_rate) < 1e-6

    def test_win_rate_all_wins(self):
        """测试全胜情况"""
        context = RewardCalculationContext(
            returns=[0.05, 0.02, 0.08, 0.03, 0.06, 0.01, 0.04],  # 全部正收�?            prices=[100, 105, 107, 115, 119, 126, 127, 132],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020, 1080],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value == 1.0  # 全胜时胜率为1
        assert result.confidence > 0.0

    def test_win_rate_all_losses(self):
        """测试全败情况"""
        context = RewardCalculationContext(
            returns=[-0.05, -0.02, -0.08, -0.03, -0.06, -0.01, -0.04],  # 全部负收�?            prices=[100, 95, 93, 85, 82, 77, 76, 73],
            volumes=[1000, 1100, 900, 1200, 1050, 980, 1020, 1080],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        assert result.value == 0.0  # 全败时胜率为0
        assert result.confidence > 0.0


class TestTraderTypeSpecificReward:
    """交易者类型特定奖励函数测�?""

    def setup_method(self):
        """测试设置"""
        # 创建基础奖励函数
        base_config = RewardFunctionConfig(
            name="base_sharpe",
            function_type=RewardFunctionType.SHARPE_RATIO,
            weight=1.0,
            parameters={},
        )
        self.base_reward = SharpeRatioReward(base_config)

        # 创建类型映射
        self.type_mapping = {
            TraderType.STABLE: 1.2,
            TraderType.TREND: 1.0,
            TraderType.OPPORTUNISTIC: 0.8,
            TraderType.EXPLORER: 0.6,
        }

        # 创建交易者类型特定奖励函�?        self.config = RewardFunctionConfig(
            name="trader_specific_sharpe",
            function_type=RewardFunctionType.TRADER_TYPE_SPECIFIC,
            weight=1.0,
            parameters={"type_mapping": self.type_mapping},
        )

        self.reward_func = TraderTypeSpecificReward(
            self.config, self.base_reward, self.type_mapping
        )

    def test_trader_type_specific_stable_trader(self):
        """测试稳健型交易者特定奖�?""
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, 0.02, 0.06],
            prices=[100, 105, 108, 116, 118, 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        # 计算基础奖励
        base_result = self.base_reward.calculate(context)

        # 计算类型特定奖励
        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        # 稳健型交易者应�?.2倍的权重
        expected_value = base_result.value * self.type_mapping[TraderType.STABLE]
        assert abs(result.value - expected_value) < 1e-6

    def test_trader_type_specific_explorer_trader(self):
        """测试探索型交易者特定奖�?""
        context = RewardCalculationContext(
            returns=[0.15, -0.05, 0.20, -0.08, 0.12],  # 高波动收�?            prices=[100, 115, 109, 131, 120, 134],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.EXPLORER,
            risk_free_rate=0.02,
            metadata={},
        )

        # 计算基础奖励
        base_result = self.base_reward.calculate(context)

        # 计算类型特定奖励
        result = self.reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        # 探索型交易者应�?.6倍的权重
        expected_value = base_result.value * self.type_mapping[TraderType.EXPLORER]
        assert abs(result.value - expected_value) < 1e-6

    def test_trader_type_specific_unknown_trader_type(self):
        """测试未知交易者类�?""
        # 创建一个不在映射中的交易者类型上下文
        context = RewardCalculationContext(
            returns=[0.05, 0.03, 0.08, 0.02, 0.06],
            prices=[100, 105, 108, 116, 118, 125],
            volumes=[1000, 1100, 900, 1200, 1050, 980],
            trader_type=TraderType.TREND,  # 假设这个类型不在映射�?            risk_free_rate=0.02,
            metadata={},
        )

        # 临时移除TREND类型
        temp_mapping = {k: v for k, v in self.type_mapping.items() if k != TraderType.TREND}
        temp_reward_func = TraderTypeSpecificReward(self.config, self.base_reward, temp_mapping)

        result = temp_reward_func.calculate(context)

        assert isinstance(result, RewardResult)
        # 未知类型应使用默认权�?.0
        base_result = self.base_reward.calculate(context)
        assert abs(result.value - base_result.value) < 1e-6


class TestRewardFunctionEdgeCases:
    """奖励函数边界情况测试"""

    def test_empty_returns_handling(self):
        """测试空收益列表处�?""
        context = RewardCalculationContext(
            returns=[],
            prices=[100],
            volumes=[1000],
            trader_type=TraderType.STABLE,
            risk_free_rate=0.02,
            metadata={},
        )

        # 测试所有奖励函数对空收益的处理
        reward_classes = [
            SharpeRatioReward,
            MaxDrawdownPenalty,
            RiskAdjustedReturnReward,
            ProfitFactorReward,
            WinRateReward,
            VolatilityPenaltyReward,
        ]

        for reward_class in reward_classes:
            config = RewardFunctionConfig(
                name=f"test_{reward_class.__name__}",
                function_type=RewardFunctionType.SHARPE_RATIO,
                weight=1.0,
                parameters={},
            )

            reward_func = reward_class(config)

            # 验证上下文无�?            assert not reward_func.validate_context(context)

            # 计算应返回合理的默认结果
            result = reward_func.calculate(context)
            assert isinstance(result, RewardResult)
            assert isinstance(result.value, float)
            assert result.confidence >= 0.0

    def test_nan_and_inf_handling(self):
        """测试NaN和无穷大值处�?""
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

        # 应该能处理异常值而不崩溃
        result = reward_func.calculate(context)
        assert isinstance(result, RewardResult)
        assert isinstance(result.value, float)
        assert not np.isnan(result.value)
        assert not np.isinf(result.value)

    def test_extreme_values_handling(self):
        """测试极端值处�?""
        context = RewardCalculationContext(
            returns=[1000.0, -999.0, 500.0, -800.0, 300.0],  # 极端收益�?            prices=[100, 100100, 101, 50601, 10120, 13436],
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
        # 极端值应该被合理处理，不应产生NaN或无穷大
        assert not np.isnan(result.value)
        assert not np.isinf(result.value)

"""奖励函数模块

定义各种奖励函数实现,用于交易策略评估
"""

import math

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    RewardCalculationContext,
    RewardFunctionType,
)
from share.types.business_types import TraderType


class BaseRewardFunction(IRewardFunction):
    """奖励函数基类"""

    def __init__(self, name: str, function_type: RewardFunctionType):
        self._name = name
        self._function_type = function_type

    def get_name(self) -> str:
        """获取函数名称"""
        return self._name

    def get_type(self) -> RewardFunctionType:
        """获取函数类型"""
        return self._function_type

    def validate_context(self, context: RewardCalculationContext) -> bool:
        """验证上下文有效性"""
        return hasattr(context, "returns")

    def is_applicable(self, trader_type: TraderType) -> bool:
        """检查是否适用于指定的交易者类型"""
        return True

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算奖励值"""
        raise NotImplementedError


class SharpeRatioReward(BaseRewardFunction):
    """夏普比率奖励函数"""

    def __init__(self, risk_free_rate: float = 0.02):
        super().__init__("sharpe_ratio", RewardFunctionType.SHARPE_RATIO)
        self.risk_free_rate = risk_free_rate

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算夏普比率奖励"""
        if not self.validate_context(context):
            return 0.0

        returns = getattr(context, "returns", None)
        if returns is None or len(returns) == 0:
            return 0.0

        mean_return = sum(returns) / len(returns)
        if len(returns) < 2:
            return mean_return - self.risk_free_rate

        variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
        std_dev = math.sqrt(variance)
        if std_dev == 0:
            return 0.0

        sharpe_ratio = (mean_return - self.risk_free_rate) / std_dev
        return max(-2.0, min(2.0, sharpe_ratio))


class MaxDrawdownPenalty(BaseRewardFunction):
    """最大回撤惩罚函数"""

    def __init__(self, max_acceptable_drawdown: float = 0.2):
        super().__init__("max_drawdown", RewardFunctionType.MAX_DRAWDOWN)
        self.max_acceptable_drawdown = max_acceptable_drawdown

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算最大回撤惩罚"""
        if not self.validate_context(context):
            return 0.0

        max_drawdown = getattr(context, "max_drawdown", None)
        if max_drawdown is None:
            return 0.0

        if max_drawdown <= self.max_acceptable_drawdown:
            return 1.0

        penalty = (max_drawdown - self.max_acceptable_drawdown) / self.max_acceptable_drawdown
        return max(0.0, 1.0 - penalty)


class RiskAdjustedReturnReward(BaseRewardFunction):
    """风险调整收益奖励函数"""

    def __init__(self, risk_penalty_factor: float = 0.5):
        super().__init__("risk_adjusted_return", RewardFunctionType.RISK_ADJUSTED_RETURN)
        self.risk_penalty_factor = risk_penalty_factor

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算风险调整收益奖励"""
        if not self.validate_context(context):
            return 0.0

        returns = getattr(context, "returns", None)
        if returns is None or len(returns) == 0:
            return 0.0

        mean_return = sum(returns) / len(returns)
        if len(returns) < 2:
            return mean_return

        variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
        std_dev = math.sqrt(variance)
        risk_adjusted_return = mean_return - (self.risk_penalty_factor * std_dev)
        return risk_adjusted_return


class ProfitFactorReward(BaseRewardFunction):
    """盈利因子奖励函数"""

    def __init__(self):
        super().__init__("profit_factor", RewardFunctionType.PROFIT_FACTOR)

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算盈利因子奖励"""
        if not self.validate_context(context):
            return 0.0

        total_profit = getattr(context, "total_profit", 0.0)
        total_loss = getattr(context, "total_loss", 0.0)
        if total_loss == 0:
            return 2.0 if total_profit > 0 else 0.0

        profit_factor = total_profit / abs(total_loss)
        return min(3.0, profit_factor)


class WinRateReward(BaseRewardFunction):
    """胜率奖励函数"""

    def __init__(self):
        super().__init__("win_rate", RewardFunctionType.WIN_RATE)

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算胜率奖励"""
        if not self.validate_context(context):
            return 0.0

        win_trades = getattr(context, "win_trades", 0)
        total_trades = getattr(context, "total_trades", 0)
        if total_trades == 0:
            return 0.0

        win_rate = win_trades / total_trades
        return max(0.0, min(1.0, win_rate))


class VolatilityPenaltyReward(BaseRewardFunction):
    """波动率惩罚函数"""

    def __init__(self, target_volatility: float = 0.15):
        super().__init__("volatility_penalty", RewardFunctionType.VOLATILITY_PENALTY)
        self.target_volatility = target_volatility

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算波动率惩罚"""
        if not self.validate_context(context):
            return 0.0

        returns = getattr(context, "returns", None)
        if returns is None or len(returns) < 2:
            return 0.0

        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
        volatility = math.sqrt(variance)

        if volatility <= self.target_volatility:
            return 1.0

        penalty = (volatility - self.target_volatility) / self.target_volatility
        return max(0.0, 1.0 - penalty)


class TotalReturnReward(BaseRewardFunction):
    """总收益奖励函数"""

    def __init__(self):
        super().__init__("total_return", RewardFunctionType.TOTAL_RETURN)

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算总收益奖励"""
        if not self.validate_context(context):
            return 0.0

        total_return = getattr(context, "total_return", 0.0)
        return total_return


class SortinoRatioReward(BaseRewardFunction):
    """索提诺比率奖励函数"""

    def __init__(self, risk_free_rate: float = 0.02):
        super().__init__("sortino_ratio", RewardFunctionType.SORTINO_RATIO)
        self.risk_free_rate = risk_free_rate

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算索提诺比率奖励"""
        if not self.validate_context(context):
            return 0.0

        returns = getattr(context, "returns", None)
        if returns is None or len(returns) == 0:
            return 0.0

        mean_return = sum(returns) / len(returns)
        negative_returns = [r for r in returns if r < 0]
        if len(negative_returns) == 0:
            return 2.0

        downside_variance = sum(r**2 for r in negative_returns) / len(negative_returns)
        downside_deviation = math.sqrt(downside_variance)
        if downside_deviation == 0:
            return 2.0

        sortino_ratio = (mean_return - self.risk_free_rate) / downside_deviation
        return max(-2.0, min(2.0, sortino_ratio))


class TraderTypeSpecificReward(BaseRewardFunction):
    """交易者类型特定函数"""

    def __init__(self, trader_type: TraderType):
        super().__init__(
            f"trader_type_specific_{trader_type.value}",
            RewardFunctionType.CUSTOM,
        )
        self.trader_type = trader_type

    def calculate(self, context: RewardCalculationContext) -> float:
        """计算交易者类型特定奖励"""
        if not self.validate_context(context):
            return 0.0

        if context.trader_type != self.trader_type:
            return 0.0

        # 根据交易者类型调整奖励策略
        if self.trader_type == TraderType.STABLE:
            return self._calculate_conservative_reward(context)
        if self.trader_type == TraderType.TREND:
            return self._calculate_aggressive_reward(context)
        if self.trader_type == TraderType.OPPORTUNISTIC:
            return self._calculate_balanced_reward(context)
        return 0.0

    def _calculate_conservative_reward(self, context: RewardCalculationContext) -> float:
        """稳健型交易者奖励"""
        max_drawdown = getattr(context, "max_drawdown", 0.0)
        volatility_penalty = 1.0 - min(1.0, max_drawdown / 0.1)
        return volatility_penalty

    def _calculate_aggressive_reward(self, context: RewardCalculationContext) -> float:
        """趋势型交易者奖励"""
        total_return = getattr(context, "total_return", 0.0)
        return min(2.0, max(-1.0, total_return))

    def _calculate_balanced_reward(self, context: RewardCalculationContext) -> float:
        """机会型交易者奖励"""
        returns = getattr(context, "returns", None)
        if returns is None or len(returns) < 2:
            return 0.0

        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
        std_dev = math.sqrt(variance)
        # 稳定性和收益的平衡
        stability_score = 1.0 / (1.0 + std_dev)
        return mean_return * stability_score

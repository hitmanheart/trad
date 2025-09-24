"""
奖励函数抽象层实现

提供奖励函数的抽象基类和常用奖励函数的具体实现。
支持不同交易者类型的差异化奖励策略。
"""

import math
from abc import ABC

from contracts.reward_function_contracts import (
    IRewardFunction,
    RewardCalculationContext,
    RewardFunctionType,
)
from core.enums import TraderType


class BaseRewardFunction(IRewardFunction, ABC):
    """奖励函数基类"""

    def __init__(
        self,
        name: str,
        function_type: RewardFunctionType,
        applicable_trader_types: list[TraderType] | None = None,
    ):
        self._name = name
        self._function_type = function_type
        self._applicable_trader_types = applicable_trader_types or list(TraderType)

    def get_name(self) -> str:
        return self._name

    def get_type(self) -> RewardFunctionType:
        return self._function_type

    def is_applicable(self, trader_type: TraderType) -> bool:
        return trader_type in self._applicable_trader_types

    def validate_context(self, context: RewardCalculationContext) -> bool:
        """验证计算上下文"""
        if not super().validate_context(context):
            return False

        if not self.is_applicable(context.trader_type):
            return False

        return True


class SharpeRatioReward(BaseRewardFunction):
    """夏普比率奖励函数"""

    def __init__(self, risk_free_rate: float = 0.02):
        super().__init__("sharpe_ratio", RewardFunctionType.SHARPE_RATIO)
        self.risk_free_rate = risk_free_rate

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for Sharpe ratio calculation")

        metrics = context.performance_metrics
        
        # 优先使用预计算的sharpe_ratio
        if "sharpe_ratio" in metrics:
            sharpe = metrics["sharpe_ratio"]
        else:
            # 回退到基于returns和volatility计算
            returns = metrics.get("returns", [])
            volatility = metrics.get("volatility", 0.0)
            
            if volatility <= 0 or not returns:
                return 0.0
            
            # 如果returns是列表，计算平均收益率
            if isinstance(returns, list):
                mean_return = sum(returns) / len(returns) if returns else 0.0
            else:
                mean_return = returns
            
            sharpe = (mean_return - self.risk_free_rate) / volatility
        
        # 归一化到0-1区间，使用sigmoid函数
        return 1.0 / (1.0 + math.exp(-sharpe))


class MaxDrawdownPenalty(BaseRewardFunction):
    """最大回撤惩罚函数"""

    def __init__(self, max_acceptable_drawdown: float = 0.2):
        super().__init__("max_drawdown_penalty", RewardFunctionType.MAX_DRAWDOWN)
        self.max_acceptable_drawdown = max_acceptable_drawdown

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for max drawdown calculation")

        metrics = context.performance_metrics
        max_drawdown = abs(metrics.get("max_drawdown", 0.0))

        if max_drawdown <= self.max_acceptable_drawdown:
            return 1.0

        # 超过可接受回撤时的惩罚
        penalty_ratio = max_drawdown / self.max_acceptable_drawdown
        return max(0.0, 1.0 - (penalty_ratio - 1.0))


class RiskAdjustedReturnReward(BaseRewardFunction):
    """风险调整收益奖励函数"""

    def __init__(self, risk_penalty_factor: float = 0.5):
        super().__init__("risk_adjusted_return", RewardFunctionType.RISK_ADJUSTED_RETURN)
        self.risk_penalty_factor = risk_penalty_factor

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for risk adjusted return calculation")

        metrics = context.performance_metrics
        returns = metrics.get("returns", 0.0)
        volatility = metrics.get("volatility", 0.0)

        # 风险调整收益 = 收益 - 风险惩罚
        risk_penalty = volatility * self.risk_penalty_factor
        adjusted_return = returns - risk_penalty

        # 使用tanh函数归一化
        return (math.tanh(adjusted_return) + 1.0) / 2.0


class ProfitFactorReward(BaseRewardFunction):
    """盈利因子奖励函数"""

    def __init__(self):
        super().__init__("profit_factor", RewardFunctionType.PROFIT_FACTOR)

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for profit factor calculation")

        metrics = context.performance_metrics
        gross_profit = metrics.get("gross_profit", 0.0)
        gross_loss = abs(metrics.get("gross_loss", 0.0))

        if gross_loss <= 0:
            return 1.0 if gross_profit > 0 else 0.0

        profit_factor = gross_profit / gross_loss
        # 归一化：profit_factor > 1为好，使用对数函数
        if profit_factor <= 1.0:
            return 0.0

        return min(1.0, math.log(profit_factor) / math.log(3.0))  # 以3为基准


class WinRateReward(BaseRewardFunction):
    """胜率奖励函数"""

    def __init__(self):
        super().__init__("win_rate", RewardFunctionType.WIN_RATE)

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for win rate calculation")

        metrics = context.performance_metrics
        win_rate = metrics.get("win_rate", 0.0)

        # 胜率本身就在0-1区间
        return max(0.0, min(1.0, win_rate))


class VolatilityPenaltyReward(BaseRewardFunction):
    """波动率惩罚奖励函数"""

    def __init__(self, target_volatility: float = 0.15):
        super().__init__("volatility_penalty", RewardFunctionType.VOLATILITY_PENALTY)
        self.target_volatility = target_volatility

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for volatility penalty calculation")

        metrics = context.performance_metrics
        volatility = metrics.get("volatility", 0.0)

        if volatility <= self.target_volatility:
            return 1.0

        # 超过目标波动率时的惩罚
        penalty_ratio = volatility / self.target_volatility
        return max(0.0, 1.0 / penalty_ratio)


class TraderTypeSpecificReward(BaseRewardFunction):
    """交易者类型特定奖励函数"""

    def __init__(self, trader_type: TraderType):
        name = f"{trader_type.value}_specific_reward"
        super().__init__(name, RewardFunctionType.CUSTOM, [trader_type])
        self.trader_type = trader_type

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError(f"Invalid context for {self.trader_type.value} specific reward")

        metrics = context.performance_metrics

        if self.trader_type == TraderType.STABLE:
            # 稳定型：重视低波动和稳定收益
            volatility = metrics.get("volatility", 0.0)
            returns = metrics.get("returns", 0.0)
            stability_score = (1.0 - min(1.0, volatility / 0.1)) * 0.6 + returns * 0.4
            return max(0.0, min(1.0, stability_score))

        elif self.trader_type == TraderType.TREND:
            # 趋势型：重视趋势捕获能力
            trend_capture = metrics.get("trend_capture_ratio", 0.0)
            returns = metrics.get("returns", 0.0)
            trend_score = trend_capture * 0.7 + returns * 0.3
            return max(0.0, min(1.0, trend_score))

        elif self.trader_type == TraderType.OPPORTUNISTIC:
            # 机会型：重视高收益和快速反应
            returns = metrics.get("returns", 0.0)
            reaction_speed = metrics.get("reaction_speed", 0.0)
            opportunity_score = returns * 0.8 + reaction_speed * 0.2
            return max(0.0, min(1.0, opportunity_score))

        elif self.trader_type == TraderType.EXPLORER:
            # 探索型：重视多样性和创新性
            diversity_score = metrics.get("strategy_diversity", 0.0)
            innovation_score = metrics.get("innovation_score", 0.0)
            exploration_score = diversity_score * 0.6 + innovation_score * 0.4
            return max(0.0, min(1.0, exploration_score))

        return 0.0


class TotalReturnReward(BaseRewardFunction):
    """总收益率奖励函数"""

    def __init__(self):
        super().__init__("total_return", RewardFunctionType.TOTAL_RETURN)

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for total return calculation")

        metrics = context.performance_metrics
        total_return = metrics.get("total_return", 0.0)

        # 使用tanh函数归一化到0-1区间
        # tanh将(-∞, +∞)映射到(-1, 1)，然后调整到(0, 1)
        return (math.tanh(total_return) + 1.0) / 2.0


class SortinoRatioReward(BaseRewardFunction):
    """索提诺比率奖励函数"""

    def __init__(self, risk_free_rate: float = 0.0):
        super().__init__("sortino_ratio", RewardFunctionType.SORTINO_RATIO)
        self.risk_free_rate = risk_free_rate

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for Sortino ratio calculation")

        metrics = context.performance_metrics
        
        # 优先使用预计算的sortino_ratio
        if "sortino_ratio" in metrics:
            sortino = metrics["sortino_ratio"]
        else:
            # 回退到基于returns计算
            returns = metrics.get("returns", [])
            if not returns or len(returns) == 0:
                return 0.0
            
            # 计算超额收益
            excess_returns = [r - self.risk_free_rate for r in returns]
            downside_returns = [r for r in excess_returns if r < 0]
            
            if len(downside_returns) == 0:
                # 没有负收益时，如果平均超额收益为正则返回高分
                avg_excess = sum(excess_returns) / len(excess_returns)
                return 1.0 if avg_excess > 0 else 0.5
            
            # 计算下行标准差
            downside_std = math.sqrt(sum(r**2 for r in downside_returns) / len(downside_returns))
            if downside_std == 0:
                return 0.5
            
            # 计算索提诺比率
            avg_excess = sum(excess_returns) / len(excess_returns)
            sortino = avg_excess / downside_std

        # 使用sigmoid函数归一化到0-1区间
        return 1.0 / (1.0 + math.exp(-sortino))

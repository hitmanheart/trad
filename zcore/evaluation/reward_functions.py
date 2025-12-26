import math
from dataclasses import dataclass
from typing import Any

from share.types.business_types import TraderType


@dataclass
class RewardCalculationContext:
    trader_type: TraderType
    performance_metrics: dict[str, float]
    historical_data: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.historical_data is None:
            self.historical_data = {}
        if self.metadata is None:
            self.metadata = {}


class BaseRewardFunction:
    def __init__(self, name: str, function_type: Any):
        self.name = name
        self.function_type = function_type
        self.metadata: dict[str, Any] = {}

    def calculate(self, context: RewardCalculationContext) -> float:
        raise NotImplementedError

    def validate_context(self, context: RewardCalculationContext) -> bool:
        return bool(context.performance_metrics)


class RewardFunctionType:
    SHARPE_RATIO = "sharpe_ratio"
    MAX_DRAWDOWN = "max_drawdown"
    RISK_ADJUSTED_RETURN = "risk_adjusted_return"
    PROFIT_FACTOR = "profit_factor"


class SharpeRatioReward(BaseRewardFunction):
    def __init__(self, risk_free_rate: float = 0.02):
        super().__init__("sharpe_ratio", RewardFunctionType.SHARPE_RATIO)
        self.risk_free_rate = risk_free_rate

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for Sharpe ratio calculation")

        metrics = context.performance_metrics
        if "sharpe_ratio" in metrics:
            sharpe = metrics["sharpe_ratio"]
        else:
            returns: list[float] | float = metrics.get("returns", [])
            volatility: float = metrics.get("volatility", 0.0)
            if volatility <= 0 or not returns:
                return 0.0
            if isinstance(returns, list):
                mean_return = sum(returns) / len(returns) if returns else 0.0
            else:
                mean_return = returns
            sharpe = (mean_return - self.risk_free_rate) / volatility

        return 1.0 / (1.0 + math.exp(-sharpe))


class MaxDrawdownPenalty(BaseRewardFunction):
    def __init__(self, max_acceptable_drawdown: float = 0.2):
        super().__init__("max_drawdown_penalty", RewardFunctionType.MAX_DRAWDOWN)
        self.max_acceptable_drawdown = max_acceptable_drawdown

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for max drawdown calculation")

        metrics = context.performance_metrics
        max_drawdown: float = abs(metrics.get("max_drawdown", 0.0))

        if max_drawdown <= self.max_acceptable_drawdown:
            return 1.0

        penalty_ratio = max_drawdown / self.max_acceptable_drawdown
        return max(0.0, 1.0 - (penalty_ratio - 1.0))


class RiskAdjustedReturnReward(BaseRewardFunction):
    def __init__(self, risk_penalty_factor: float = 0.5):
        super().__init__("risk_adjusted_return", RewardFunctionType.RISK_ADJUSTED_RETURN)
        self.risk_penalty_factor = risk_penalty_factor

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            raise ValueError("Invalid context for risk adjusted return calculation")

        metrics = context.performance_metrics
        returns: float = metrics.get("returns", 0.0)
        volatility: float = metrics.get("volatility", 0.0)

        risk_penalty = volatility * self.risk_penalty_factor
        adjusted_return = returns - risk_penalty

        return (math.tanh(adjusted_return) + 1.0) / 2.0

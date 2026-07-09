"""奖励函数具体实现

文件路径: zcore/evaluation/reward_functions.py
文件职责: 提供奖励函数抽象层的具体实现，确保与 reward_function_contracts 契约对齐。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from statistics import mean
from typing import cast

from share.contracts.reward_function_contracts import (
    IRewardFunction,
    JsonDict,
    RewardCalculationContext,
    RewardFunctionConfig,
    RewardFunctionType,
)
from share.types.business_types import TraderType


def _as_float(value: object, default: float = 0.0) -> float:
    try:
        if isinstance(value, (str, bytes, int, float)):
            return float(value)
        float_method = getattr(value, "__float__", None)
        if callable(float_method):
            float_value = float_method()
            if isinstance(float_value, float):
                return float_value
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            index_value = index_method()
            if isinstance(index_value, int):
                return float(index_value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


class BaseRewardFunction(IRewardFunction):
    """奖励函数基类，负责保持契约字段与默认配置。"""

    def __init__(
        self,
        config: RewardFunctionConfig | None,
        *,
        default_name: str,
        function_type: RewardFunctionType,
        default_parameters: JsonDict | None = None,
    ) -> None:
        canonical_name = default_name or function_type.value
        default_parameters = default_parameters or {}

        if config is None:
            config = RewardFunctionConfig(
                name=canonical_name,
                function_type=function_type,
                weight=1.0,
                parameters=default_parameters.copy(),
                trader_types=None,
            )
        else:
            # 强制收敛到契约约定的 name/type，避免注册表 Name mismatch
            config.name = canonical_name
            config.function_type = function_type
            config.parameters = config.parameters or {}
            for key, value in default_parameters.items():
                config.parameters.setdefault(key, value)

        self.config = config

    # ========== 契约接口 ==========
    def get_name(self) -> str:  # noqa: D401 - 契约方法，语义自解释
        return self.config.name

    def get_type(self) -> RewardFunctionType:
        return self.config.function_type

    def is_applicable(self, trader_type: TraderType) -> bool:
        if self.config.trader_types is None:
            return True
        return trader_type in self.config.trader_types

    def validate_context(self, context: RewardCalculationContext) -> bool:
        return (
            isinstance(context, RewardCalculationContext)
            and context.trader_type is not None
            and isinstance(context.performance_metrics, dict)
        )

    # ========== 工具方法 ==========
    @staticmethod
    def _as_sequence(value: object) -> list[float]:
        if value is None:
            return []
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            values: list[float] = []
            for item in value:
                converted = _as_float(item, default=math.nan)
                if math.isnan(converted):
                    return []
                values.append(converted)
            return values
        converted_value = _as_float(value, default=math.nan)
        return [] if math.isnan(converted_value) else [converted_value]

    def _get_metric(self, metrics: Mapping[str, object], key: str, default: float = 0.0) -> float:
        return _as_float(metrics.get(key, default), default)

    def get_config(self) -> RewardFunctionConfig:
        return self.config


class SharpeRatioReward(BaseRewardFunction):
    def __init__(
        self,
        config: RewardFunctionConfig | None = None,
        risk_free_rate: float | None = None,
    ) -> None:
        params: JsonDict = {"risk_free_rate": 0.02 if risk_free_rate is None else risk_free_rate}
        if isinstance(config, RewardFunctionConfig) and risk_free_rate is not None:
            config.parameters = config.parameters or {}
            config.parameters["risk_free_rate"] = risk_free_rate

        super().__init__(
            config,
            default_name="sharpe_ratio",
            function_type=RewardFunctionType.SHARPE_RATIO,
            default_parameters=params,
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        if "sharpe_ratio" in metrics:
            sharpe = self._get_metric(metrics, "sharpe_ratio", 0.0)
            return float(1.0 / (1.0 + math.exp(-sharpe)))

        returns = self._as_sequence(metrics.get("returns"))
        volatility = self._get_metric(metrics, "volatility", 0.0)
        risk_free_rate = _as_float((self.config.parameters or {}).get("risk_free_rate", 0.02), 0.02)

        if not returns:
            return 0.0

        if volatility <= 0:
            # 尝试用样本标准差兜底
            volatility = self._stddev(returns)

        if volatility <= 0:
            return 0.0

        excess_returns = [r - risk_free_rate for r in returns]
        sharpe = mean(excess_returns) / volatility
        # 归一化到 (0,1)
        return float(1.0 / (1.0 + math.exp(-sharpe)))

    @staticmethod
    def _stddev(values: Iterable[float]) -> float:
        seq = list(values)
        n = len(seq)
        if n <= 1:
            return 0.0
        avg = sum(seq) / n
        variance = sum((x - avg) ** 2 for x in seq) / (n - 1)
        return math.sqrt(variance)


class MaxDrawdownPenalty(BaseRewardFunction):
    def __init__(
        self,
        config: RewardFunctionConfig | None = None,
        max_acceptable_drawdown: float | None = None,
    ) -> None:
        params: JsonDict = {"max_acceptable_drawdown": 0.2}
        if max_acceptable_drawdown is not None:
            params["max_acceptable_drawdown"] = max_acceptable_drawdown
            if isinstance(config, RewardFunctionConfig):
                config.parameters = config.parameters or {}
                config.parameters["max_acceptable_drawdown"] = max_acceptable_drawdown

        super().__init__(
            config,
            default_name="max_drawdown_penalty",
            function_type=RewardFunctionType.MAX_DRAWDOWN,
            default_parameters=params,
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        max_drawdown = abs(self._get_metric(metrics, "max_drawdown", 0.0))
        limit = _as_float((self.config.parameters or {}).get("max_acceptable_drawdown", 0.2), 0.2)

        if limit <= 0:
            return 0.0

        if max_drawdown <= limit:
            return 1.0

        # 简单线性惩罚，越超标越接近 0
        ratio = max_drawdown / limit
        return max(0.0, 1.0 - (ratio - 1.0))


class RiskAdjustedReturnReward(BaseRewardFunction):
    def __init__(
        self,
        config: RewardFunctionConfig | None = None,
        risk_penalty_factor: float | None = None,
    ) -> None:
        params: JsonDict = {"risk_penalty_factor": 0.5}
        if risk_penalty_factor is not None:
            params["risk_penalty_factor"] = risk_penalty_factor
            if isinstance(config, RewardFunctionConfig):
                config.parameters = config.parameters or {}
                config.parameters["risk_penalty_factor"] = risk_penalty_factor

        super().__init__(
            config,
            default_name="risk_adjusted_return",
            function_type=RewardFunctionType.RISK_ADJUSTED_RETURN,
            default_parameters=params,
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        returns = self._get_metric(metrics, "returns", 0.0)
        volatility = self._get_metric(metrics, "volatility", 0.0)
        penalty = _as_float((self.config.parameters or {}).get("risk_penalty_factor", 0.5), 0.5)

        adjusted = returns - (volatility * penalty)
        return float(adjusted)


class ProfitFactorReward(BaseRewardFunction):
    def __init__(self, config: RewardFunctionConfig | None = None) -> None:
        super().__init__(
            config,
            default_name="profit_factor",
            function_type=RewardFunctionType.PROFIT_FACTOR,
            default_parameters={},
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        gross_profit = self._get_metric(metrics, "gross_profit", 0.0)
        gross_loss = abs(self._get_metric(metrics, "gross_loss", 0.0))

        if gross_loss == 0:
            return 1.0 if gross_profit > 0 else 0.0

        ratio = gross_profit / gross_loss
        if ratio <= 0:
            return 0.0
        # 上限归一到 1.0，保持单调
        return min(1.0, ratio)


class WinRateReward(BaseRewardFunction):
    def __init__(self, config: RewardFunctionConfig | None = None) -> None:
        super().__init__(
            config,
            default_name="win_rate",
            function_type=RewardFunctionType.WIN_RATE,
            default_parameters={},
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        if "win_rate" in metrics:
            rate = self._get_metric(metrics, "win_rate", 0.0)
            return max(0.0, min(rate, 1.0))

        wins = self._get_metric(metrics, "win_trades", 0.0)
        total = self._get_metric(metrics, "total_trades", 0.0)
        if total <= 0:
            return 0.0
        return max(0.0, min(wins / total, 1.0))


class VolatilityPenaltyReward(BaseRewardFunction):
    def __init__(
        self,
        config: RewardFunctionConfig | None = None,
        target_volatility: float | None = None,
    ) -> None:
        params: JsonDict = {"target_volatility": 0.15}
        if target_volatility is not None:
            params["target_volatility"] = target_volatility
            if isinstance(config, RewardFunctionConfig):
                config.parameters = config.parameters or {}
                config.parameters["target_volatility"] = target_volatility

        super().__init__(
            config,
            default_name="volatility_penalty",
            function_type=RewardFunctionType.VOLATILITY_PENALTY,
            default_parameters=params,
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        volatility = self._get_metric(metrics, "volatility", 0.0)
        target = _as_float((self.config.parameters or {}).get("target_volatility", 0.15), 0.15)

        if target <= 0:
            return 0.0
        if volatility <= 0:
            return 1.0
        if volatility <= target:
            return 1.0

        return max(0.0, target / volatility)


class TotalReturnReward(BaseRewardFunction):
    def __init__(self, config: RewardFunctionConfig | None = None) -> None:
        super().__init__(
            config,
            default_name="total_return",
            function_type=RewardFunctionType.TOTAL_RETURN,
            default_parameters={},
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        if "total_return" in metrics:
            return self._get_metric(metrics, "total_return", 0.0)

        returns = self._as_sequence(metrics.get("returns"))
        if not returns:
            return 0.0
        return sum(returns)


class SortinoRatioReward(BaseRewardFunction):
    def __init__(
        self,
        config: RewardFunctionConfig | None = None,
        risk_free_rate: float | None = None,
    ) -> None:
        params: JsonDict = {"risk_free_rate": 0.02 if risk_free_rate is None else risk_free_rate}
        if isinstance(config, RewardFunctionConfig) and risk_free_rate is not None:
            config.parameters = config.parameters or {}
            config.parameters["risk_free_rate"] = risk_free_rate

        super().__init__(
            config,
            default_name="sortino_ratio",
            function_type=RewardFunctionType.SORTINO_RATIO,
            default_parameters=params,
        )

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        returns = self._as_sequence(metrics.get("returns"))
        if not returns:
            return 0.0

        risk_free_rate = self._get_metric(metrics, "risk_free_rate", 0.0)
        downside = [min(0.0, r - risk_free_rate) for r in returns]
        downside_dev = self._stddev(downside) if any(downside) else 0.0

        if downside_dev == 0:
            return 0.0

        avg_excess = mean([r - risk_free_rate for r in returns])
        return avg_excess / abs(downside_dev)

    @staticmethod
    def _stddev(values: Iterable[float]) -> float:
        seq = list(values)
        n = len(seq)
        if n <= 1:
            return 0.0
        avg = sum(seq) / n
        variance = sum((x - avg) ** 2 for x in seq) / (n - 1)
        return math.sqrt(variance)


class TraderTypeSpecificReward(BaseRewardFunction):
    def __init__(
        self,
        trader_type: TraderType,
        weights: dict[str, float] | None = None,
        config: RewardFunctionConfig | None = None,
    ) -> None:
        self.trader_type = trader_type
        default_weights = weights or {
            "returns": 0.4,
            "trend_capture_ratio": 0.3,
            "reaction_speed": 0.3,
        }

        if config is None:
            config = RewardFunctionConfig(
                name=f"trader_specific_{trader_type.value}",
                function_type=RewardFunctionType.CUSTOM,
                trader_types=[trader_type],
                parameters={"weights": default_weights},
                weight=1.0,
            )
        else:
            config.name = f"trader_specific_{trader_type.value}"
            config.function_type = RewardFunctionType.CUSTOM
            config.trader_types = [trader_type]
            config.parameters = config.parameters or {}
            config.parameters.setdefault("weights", default_weights)

        super().__init__(
            config,
            default_name=config.name,
            function_type=RewardFunctionType.CUSTOM,
            default_parameters=config.parameters,
        )

    def is_applicable(self, trader_type: TraderType) -> bool:
        return trader_type == self.trader_type

    def calculate(self, context: RewardCalculationContext) -> float:
        if not self.validate_context(context):
            return 0.0

        metrics = context.performance_metrics or {}
        weights: dict[str, float] = cast(
            dict[str, float],
            (self.config.parameters or {}).get("weights", {}),
        )
        total_weight = sum(weights.values()) or 1.0

        score = 0.0
        for key, weight in weights.items():
            value = self._get_metric(metrics, key, 0.0)
            score += weight * value

        normalized = score / total_weight
        return float(max(0.0, min(normalized, 1.0)))

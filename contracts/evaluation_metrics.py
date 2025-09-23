"""
统一指标Schema定义模块

本模块提供标准化的性能指标数据结构和计算工具函数，
用于统一项目中的评估指标定义和计算逻辑。

主要组件：
- PerformanceMetrics: 标准化性能指标数据类
- EvaluationResult: 评估结果数据类
- 指标计算工具函数集合
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
from numpy.typing import NDArray


@dataclass
class PerformanceMetrics:
    """
    标准化性能指标数据类

    统一定义所有性能评估指标，确保跨模块一致性。
    与现有BasePerformanceMetrics保持字段兼容。
    """

    # 收益指标
    total_return: float = 0.0
    annualized_return: float = 0.0
    cumulative_return: float = 0.0

    # 风险指标
    volatility: float = 0.0
    max_drawdown: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0

    # 交易指标
    win_rate: float = 0.0
    profit_loss_ratio: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0

    # 稳定性指标
    stability: float = 0.0
    consistency: float = 0.0

    # 基准比较指标
    alpha: float = 0.0
    beta: float = 0.0
    information_ratio: float = 0.0
    tracking_error: float = 0.0

    # 元数据
    calculation_date: datetime | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式，便于序列化和传输"""
        result = {}
        for key, value in self.__dict__.items():
            if isinstance(value, datetime):
                result[key] = value.isoformat() if value else None
            else:
                result[key] = value
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PerformanceMetrics":
        """从字典创建实例，支持反序列化"""
        # 处理日期字段
        for date_field in ["calculation_date", "period_start", "period_end"]:
            if data.get(date_field) and isinstance(data[date_field], str):
                data[date_field] = datetime.fromisoformat(data[date_field])

        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class EvaluationResult:
    """
    评估结果数据类

    封装完整的评估结果，包括性能指标、元数据和诊断信息。
    """

    # 核心指标
    performance_metrics: PerformanceMetrics

    # 评估元数据
    evaluator_type: str = ""
    evaluation_mode: str = ""
    strategy_id: str = ""

    # 诊断信息
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    # 原始数据引用
    raw_returns: NDArray[np.float64] | None = None
    benchmark_returns: NDArray[np.float64] | None = None

    # 计算状态
    is_valid: bool = True
    calculation_time_ms: float = 0.0

    def add_warning(self, message: str) -> None:
        """添加警告信息"""
        self.warnings.append(message)

    def add_error(self, message: str) -> None:
        """添加错误信息并标记为无效"""
        self.errors.append(message)
        self.is_valid = False

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        result = {
            "performance_metrics": self.performance_metrics.to_dict(),
            "evaluator_type": self.evaluator_type,
            "evaluation_mode": self.evaluation_mode,
            "strategy_id": self.strategy_id,
            "warnings": self.warnings,
            "errors": self.errors,
            "is_valid": self.is_valid,
            "calculation_time_ms": self.calculation_time_ms,
        }

        # 处理numpy数组
        if self.raw_returns is not None:
            result["raw_returns"] = self.raw_returns.tolist()
        if self.benchmark_returns is not None:
            result["benchmark_returns"] = self.benchmark_returns.tolist()

        return result


# 指标计算工具函数


def calculate_sharpe_ratio(returns: NDArray[np.float64], risk_free_rate: float = 0.0) -> float:
    """
    计算夏普比率

    Args:
        returns: 收益率序列
        risk_free_rate: 无风险利率

    Returns:
        夏普比率值
    """
    if len(returns) == 0:
        return 0.0

    excess_returns = returns - risk_free_rate
    if np.std(excess_returns) == 0:
        return 0.0

    return float(np.mean(excess_returns) / np.std(excess_returns))


def calculate_max_drawdown(cumulative_returns: NDArray[np.float64]) -> float:
    """
    计算最大回撤

    Args:
        cumulative_returns: 累积收益率序列

    Returns:
        最大回撤值（正数）
    """
    if len(cumulative_returns) == 0:
        return 0.0

    peak = np.maximum.accumulate(cumulative_returns)
    drawdown = (peak - cumulative_returns) / peak
    return float(np.max(drawdown))


def calculate_sortino_ratio(returns: NDArray[np.float64], risk_free_rate: float = 0.0) -> float:
    """
    计算索提诺比率

    Args:
        returns: 收益率序列
        risk_free_rate: 无风险利率

    Returns:
        索提诺比率值
    """
    if len(returns) == 0:
        return 0.0

    excess_returns = returns - risk_free_rate
    downside_returns = excess_returns[excess_returns < 0]

    if len(downside_returns) == 0:
        return float("inf") if np.mean(excess_returns) > 0 else 0.0

    downside_deviation = np.std(downside_returns)
    if downside_deviation == 0:
        return 0.0

    return float(np.mean(excess_returns) / downside_deviation)


def calculate_calmar_ratio(returns: NDArray[np.float64]) -> float:
    """
    计算卡玛比率

    Args:
        returns: 收益率序列

    Returns:
        卡玛比率值
    """
    if len(returns) == 0:
        return 0.0

    cumulative_returns = np.cumprod(1 + returns)
    max_dd = calculate_max_drawdown(cumulative_returns.astype(np.float64))

    if max_dd == 0:
        return float("inf") if np.mean(returns) > 0 else 0.0

    annualized_return = (cumulative_returns[-1] ** (252 / len(returns))) - 1
    return float(annualized_return / max_dd)


def calculate_win_rate(returns: NDArray[np.float64]) -> float:
    """
    计算胜率

    Args:
        returns: 收益率序列

    Returns:
        胜率（0-1之间）
    """
    if len(returns) == 0:
        return 0.0

    winning_trades = np.sum(returns > 0)
    return winning_trades / len(returns)


def calculate_profit_loss_ratio(returns: NDArray[np.float64]) -> float:
    """
    计算盈亏比

    Args:
        returns: 收益率序列

    Returns:
        盈亏比值
    """
    if len(returns) == 0:
        return 0.0

    winning_returns = returns[returns > 0]
    losing_returns = returns[returns < 0]

    if len(winning_returns) == 0 or len(losing_returns) == 0:
        return 0.0

    avg_win = np.mean(winning_returns)
    avg_loss = np.abs(np.mean(losing_returns))

    if avg_loss == 0:
        return float("inf")

    return float(avg_win / avg_loss)


def calculate_information_ratio(
    returns: NDArray[np.float64], benchmark_returns: NDArray[np.float64]
) -> float:
    """
    计算信息比率

    Args:
        returns: 策略收益率序列
        benchmark_returns: 基准收益率序列

    Returns:
        信息比率值
    """
    if len(returns) == 0 or len(benchmark_returns) == 0:
        return 0.0

    # 确保长度一致
    min_len = min(len(returns), len(benchmark_returns))
    returns = returns[:min_len]
    benchmark_returns = benchmark_returns[:min_len]

    excess_returns = returns - benchmark_returns
    tracking_error = np.std(excess_returns)

    if tracking_error == 0:
        return 0.0

    return float(np.mean(excess_returns) / tracking_error)


def normalize_performance_metrics(
    metrics: PerformanceMetrics, method: str = "z_score"
) -> PerformanceMetrics:
    """
    标准化性能指标

    Args:
        metrics: 原始性能指标
        method: 标准化方法 ("z_score", "min_max", "robust")

    Returns:
        标准化后的性能指标
    """
    # 创建副本避免修改原始数据
    normalized = PerformanceMetrics(**metrics.to_dict())

    # 定义需要标准化的指标字段
    numeric_fields = [
        "total_return",
        "annualized_return",
        "volatility",
        "max_drawdown",
        "sharpe_ratio",
        "sortino_ratio",
        "calmar_ratio",
        "win_rate",
        "profit_loss_ratio",
        "stability",
        "alpha",
        "beta",
        "information_ratio",
    ]

    if method == "z_score":
        # Z-score标准化（这里简化处理，实际应基于历史分布）
        for field in numeric_fields:
            value = getattr(normalized, field)
            if isinstance(value, int | float) and not np.isnan(value):
                # 简化的z-score，实际应使用历史均值和标准差
                setattr(normalized, field, (value - 0) / (1 + abs(value)))

    elif method == "min_max":
        # Min-Max标准化到[0,1]区间
        for field in numeric_fields:
            value = getattr(normalized, field)
            if isinstance(value, int | float) and not np.isnan(value):
                # 简化的min-max，实际应使用历史最值
                normalized_value = max(0, min(1, (value + 1) / 2))
                setattr(normalized, field, normalized_value)

    return normalized


def create_performance_metrics_from_returns(
    returns: NDArray[np.float64],
    benchmark_returns: NDArray[np.float64] | None = None,
    risk_free_rate: float = 0.0,
) -> PerformanceMetrics:
    """
    从收益率序列创建完整的性能指标

    Args:
        returns: 策略收益率序列
        benchmark_returns: 基准收益率序列（可选）
        risk_free_rate: 无风险利率

    Returns:
        完整的性能指标对象
    """
    if len(returns) == 0:
        return PerformanceMetrics()

    # 基础计算
    cumulative_returns = np.cumprod(1 + returns)
    total_return = cumulative_returns[-1] - 1
    annualized_return = (cumulative_returns[-1] ** (252 / len(returns))) - 1
    volatility = np.std(returns) * np.sqrt(252)

    # 风险指标
    max_drawdown = calculate_max_drawdown(cumulative_returns.astype(np.float64))
    sharpe_ratio = calculate_sharpe_ratio(returns, risk_free_rate)
    sortino_ratio = calculate_sortino_ratio(returns, risk_free_rate)
    calmar_ratio = calculate_calmar_ratio(returns)

    # 交易指标
    win_rate = calculate_win_rate(returns)
    profit_loss_ratio = calculate_profit_loss_ratio(returns)
    total_trades = len(returns)
    winning_trades = int(np.sum(returns > 0))
    losing_trades = int(np.sum(returns < 0))

    # 稳定性指标（简化计算）
    stability = 1.0 - (volatility / (abs(annualized_return) + 1e-6))
    consistency = win_rate * profit_loss_ratio if profit_loss_ratio != float("inf") else win_rate

    # 基准比较指标
    alpha, beta, information_ratio, tracking_error = 0.0, 1.0, 0.0, 0.0
    if benchmark_returns is not None and len(benchmark_returns) > 0:
        information_ratio = calculate_information_ratio(returns, benchmark_returns)

        # 简化的alpha和beta计算
        min_len = min(len(returns), len(benchmark_returns))
        strategy_returns = returns[:min_len]
        bench_returns = benchmark_returns[:min_len]

        if len(bench_returns) > 1:
            covariance = np.cov(strategy_returns, bench_returns)[0, 1]
            benchmark_variance = np.var(bench_returns)

            if benchmark_variance > 0:
                beta = float(covariance / benchmark_variance)
                alpha = float(np.mean(strategy_returns) - beta * np.mean(bench_returns))

            tracking_error = float(np.std(strategy_returns - bench_returns))

    return PerformanceMetrics(
        total_return=total_return,
        annualized_return=annualized_return,
        cumulative_return=total_return,
        volatility=volatility,
        max_drawdown=max_drawdown,
        sharpe_ratio=sharpe_ratio,
        sortino_ratio=sortino_ratio,
        calmar_ratio=calmar_ratio,
        win_rate=win_rate,
        profit_loss_ratio=profit_loss_ratio,
        total_trades=total_trades,
        winning_trades=winning_trades,
        losing_trades=losing_trades,
        stability=stability,
        consistency=consistency,
        alpha=alpha,
        beta=beta,
        information_ratio=information_ratio,
        tracking_error=tracking_error,
        calculation_date=datetime.now(),
    )

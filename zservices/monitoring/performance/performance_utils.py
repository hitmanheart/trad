"""
性能工具模块
提供性能分析和可视化的工具函数，包括收益率计算、指标分析、性能图表绘制等功能。支持投资组合和策略的性能评估。
核心功能:
- 收益率和风险指标计算
- 性能图表可视化
- 回测结果分析
"""

from typing import SupportsFloat, cast

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from zinfra.logging import get_logger

logger = get_logger(__name__)

# 设置中文字体
plt.rcParams["font.sans-serif"] = ["SimHei", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def _coerce_returns_to_float_series(returns: pd.Series) -> "pd.Series[float]":
    numeric = pd.to_numeric(returns, errors="coerce")
    if isinstance(numeric, pd.Series):
        series = numeric
    else:
        series = pd.Series(numeric, index=returns.index)
    series = series.dropna()
    return series.astype(float)


def _series_scalar_to_float(value: object) -> float:
    return float(cast(SupportsFloat, value))


def calculate_performance_metrics(returns: pd.Series) -> dict[str, float]:
    """
    计算性能指标

    Args:
        returns: 收益率序列
    Returns:
        性能指标字典
    """
    numeric_returns = _coerce_returns_to_float_series(returns)
    if numeric_returns.empty:
        return {}
    metrics: dict[str, float] = {}
    try:
        # 基础统计指标
        prod_value = _series_scalar_to_float((1 + numeric_returns).prod())
        mean_value = _series_scalar_to_float(numeric_returns.mean())
        std_value = _series_scalar_to_float(numeric_returns.std())

        metrics["total_return"] = prod_value - 1.0
        metrics["annualized_return"] = (1.0 + mean_value) ** 252 - 1.0
        metrics["volatility"] = std_value * float(np.sqrt(252))

        # 夏普比率调整指标
        if metrics["volatility"] != 0:
            metrics["sharpe_ratio"] = metrics["annualized_return"] / metrics["volatility"]
        else:
            metrics["sharpe_ratio"] = 0.0

        # 最大回撤
        cumulative_returns = (1 + numeric_returns).cumprod()
        rolling_max = cumulative_returns.expanding().max()
        drawdown = (cumulative_returns - rolling_max) / rolling_max
        metrics["max_drawdown"] = _series_scalar_to_float(drawdown.min())

        # 胜率
        metrics["win_rate"] = (
            float((numeric_returns > 0).sum() / len(numeric_returns))
            if len(numeric_returns) > 0
            else 0.0
        )

        # VaR (5%分位数)
        metrics["var_5pct"] = _series_scalar_to_float(numeric_returns.quantile(0.05))

    except (TypeError, ValueError, ZeroDivisionError, FloatingPointError, KeyError, IndexError) as e:
        logger.error("计算性能指标时出错: %s", e)
    return metrics


def plot_cumulative_returns(
    data: pd.DataFrame,
    cumulative_returns_column: str = "cumulative_returns",
    title: str = "累计收益曲线",
) -> plt.Figure:
    """绘制累计收益曲线

    Args:
        data: 包含累计收益率的DataFrame
        cumulative_returns_column: 累计收益率列名
        title: 图表标题
    Returns:
        matplotlib图表对象
    """
    fig, ax = plt.subplots(figsize=(12, 6))
    try:
        if cumulative_returns_column not in data.columns:
            logger.error("列 '%s' 不存在于数据中", cumulative_returns_column)
            return fig
        # 绘制累计收益曲线
        ax.plot(
            data.index, data[cumulative_returns_column], linewidth=2, color="blue", label="累计收益"
        )
        # 添加基准线
        ax.axhline(y=0, color="gray", linestyle="--", alpha=0.7, label="基准线")
        # 设置标题和标签
        ax.set_title(title, fontsize=14, fontweight="bold")
        ax.set_xlabel("日期", fontsize=12)
        ax.set_ylabel("累计收益", fontsize=12)
        # 格式化x轴日期
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=45)
        # 添加网格和图例
        ax.grid(True, alpha=0.3)
        ax.legend()
        # 调整布局
        plt.tight_layout()
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        logger.error("绘制累计收益曲线时出错: %s", e)
    return fig


def plot_drawdown(
    data: pd.DataFrame,
    cumulative_returns_column: str = "cumulative_returns",
    title: str = "回撤分析",
) -> plt.Figure:
    """绘制回撤图
    Args:
        data: 包含累计收益率的DataFrame
        cumulative_returns_column: 累计收益率列名
        title: 图表标题
    Returns:
        matplotlib图表对象
    """
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    try:
        if cumulative_returns_column not in data.columns:
            logger.error("列 '%s' 不存在于数据中", cumulative_returns_column)
            return fig
        cumulative_returns = data[cumulative_returns_column]
        # 计算回撤
        rolling_max = cumulative_returns.expanding().max()
        drawdown = (cumulative_returns - rolling_max) / rolling_max
        # 上图:累计收益和历史最高点
        ax1.plot(data.index, cumulative_returns, linewidth=2, color="blue", label="累计收益")
        ax1.plot(data.index, rolling_max, linewidth=1, color="red", alpha=0.7, label="历史最高点")
        ax1.fill_between(data.index, cumulative_returns, rolling_max, color="red", alpha=0.2)
        ax1.set_ylabel("累计收益", fontsize=12)
        ax1.set_title(title, fontsize=14, fontweight="bold")
        ax1.legend()
        ax1.grid(True, alpha=0.3)
        # 下图:回撤
        ax2.fill_between(data.index, drawdown, 0, color="red", alpha=0.5, label="回撤")
        ax2.set_ylabel("回撤", fontsize=12)
        ax2.set_xlabel("日期", fontsize=12)
        ax2.legend()
        ax2.grid(True, alpha=0.3)
        # 格式化x轴日期
        ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        plt.setp(ax2.xaxis.get_majorticklabels(), rotation=45)
        plt.tight_layout()
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        logger.error("绘制回撤图时出错: %s", e)
    return fig


def create_performance_report(
    returns: pd.Series, benchmark_returns: pd.Series | None = None
) -> dict[str, object]:
    """创建性能报告

    Args:
        returns: 策略收益率序列
        benchmark_returns: 基准收益率序列（可选）
    Returns:
        性能报告字典
    """
    report: dict[str, object] = {}
    try:
        # 策略性能指标
        strategy_metrics = calculate_performance_metrics(returns)
        report["strategy"] = strategy_metrics
        # 基准性能指标
        if benchmark_returns is not None and not benchmark_returns.empty:
            benchmark_metrics = calculate_performance_metrics(benchmark_returns)
            report["benchmark"] = benchmark_metrics
            # 相对性能指标
            report["relative"] = {
                "alpha": strategy_metrics.get("annualized_return", 0)
                - benchmark_metrics.get("annualized_return", 0),
                "beta": calculate_beta(returns, benchmark_returns),
                "information_ratio": calculate_information_ratio(returns, benchmark_returns),
                "tracking_error": (returns - benchmark_returns).std() * np.sqrt(252),
            }
        # 时间段分析
        report["periods"] = analyze_periods(returns)
    except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError, FloatingPointError) as e:
        logger.error("创建性能报告时出错: %s", e)
        report["error"] = str(e)
    return report


def calculate_beta(returns: pd.Series, benchmark_returns: pd.Series) -> float:
    """计算Beta系数

    Args:
        returns: 策略收益
        benchmark_returns: 基准收益
    Returns:
        Beta系数
    """
    try:
        if len(returns) != len(benchmark_returns) or len(returns) < 2:
            return 0.0
        covariance = float(np.cov(returns, benchmark_returns)[0][1])
        benchmark_variance = float(np.var(benchmark_returns))
        if benchmark_variance == 0:
            return 0.0
        return covariance / benchmark_variance
    except (TypeError, ValueError, ZeroDivisionError, FloatingPointError, IndexError) as e:
        logger.error("计算Beta时出错: %s", e)
        return 0.0


def calculate_information_ratio(returns: pd.Series, benchmark_returns: pd.Series) -> float:
    """计算信息比率

    Args:
        returns: 策略收益
        benchmark_returns: 基准收益
    Returns:
        信息比率
    """
    try:
        if len(returns) != len(benchmark_returns) or len(returns) < 2:
            return 0.0
        excess_returns = returns - benchmark_returns
        tracking_error = float(excess_returns.std())
        if tracking_error == 0:
            return 0.0
        return float(excess_returns.mean()) / tracking_error
    except (AttributeError, TypeError, ValueError, ZeroDivisionError, FloatingPointError) as e:
        logger.error("计算信息比率时出错: %s", e)
        return 0.0


def analyze_periods(returns: pd.Series) -> dict[str, dict[str, float]]:
    """分析不同时间段的性能

    Args:
        returns: 收益率序列
    Returns:
        各时间段性能指标
    """
    periods: dict[str, dict[str, float]] = {}
    try:
        if returns.empty:
            return periods
        # 最近一个月
        if len(returns) >= 22:
            recent_month = returns.tail(22)
            periods["1M"] = calculate_performance_metrics(recent_month)
        # 最近三个月
        if len(returns) >= 66:
            recent_quarter = returns.tail(66)
            periods["3M"] = calculate_performance_metrics(recent_quarter)
        # 最近一年
        if len(returns) >= 252:
            recent_year = returns.tail(252)
            periods["1Y"] = calculate_performance_metrics(recent_year)
        # 全部
        periods["All"] = calculate_performance_metrics(returns)
    except (AttributeError, TypeError, ValueError) as e:
        logger.error("分析时间段性能时出错: %s", e)
    return periods


def format_performance_metrics(metrics: dict[str, float]) -> dict[str, str]:
    """格式化性能指标显示

    Args:
        metrics: 性能指标字典

    Returns:
        格式化后的指标字典
    """
    formatted: dict[str, str] = {}
    percentage_metrics = [
        "total_return",
        "annualized_return",
        "volatility",
        "max_drawdown",
        "win_rate",
        "var_5pct",
    ]
    for key, value in metrics.items():
        if key in percentage_metrics:
            formatted[key] = f"{value:.2%}"
        elif key == "sharpe_ratio":
            formatted[key] = f"{value:.3f}"
        else:
            formatted[key] = f"{value:.4f}"
    return formatted


# ==================== 导出接口 ====================
__all__ = [
    "calculate_performance_metrics",
    "plot_cumulative_returns",
    "plot_drawdown",
    "create_performance_report",
    "calculate_beta",
    "calculate_information_ratio",
    "analyze_periods",
    "format_performance_metrics",
]

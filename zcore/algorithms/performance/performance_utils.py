import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# 设置matplotlib支持中文显示字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False


def calculate_returns(data: pd.DataFrame, price_column: str = "close") -> pd.DataFrame:
    """计算收益率

    Args:
        data (pd.DataFrame): 包含价格数据的DataFrame
        price_column (str): 价格列名

    Returns:
        pd.DataFrame: 包含收益率的计算数据

    """
    data["returns"] = data[price_column].pct_change()
    return data


def calculate_cumulative_returns(
    data: pd.DataFrame,
    returns_column: str = "returns",
) -> pd.DataFrame:
    """计算累计收益率

    Args:
        data (pd.DataFrame): 包含收益率数据的DataFrame
        returns_column (str): 收益率列名

    Returns:
        pd.DataFrame: 包含累计收益率的计算数据

    """
    data["cumulative_returns"] = (1 + data[returns_column]).cumprod() - 1
    return data


def plot_equity_curve(
    data: pd.DataFrame,
    cumulative_returns_column: str = "cumulative_returns",
    title: str = "净值曲线",
) -> plt.Figure:
    """绘制净值曲线

    Args:
        data (pd.DataFrame): 包含累计收益率数据的DataFrame
        cumulative_returns_column (str): 累计收益率列名
        title (str): 图表标题

    Returns:
        matplotlib.figure.Figure: 图表对象

    """
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(data.index, 1 + data[cumulative_returns_column])
    ax.set_title(title)
    ax.set_xlabel("日期")
    ax.set_ylabel("净值")
    ax.grid(True)
    return fig


def calculate_max_drawdown(
    data: pd.DataFrame,
    cumulative_returns_column: str = "cumulative_returns",
) -> float:
    """计算最大回撤

    Args:
        data (pd.DataFrame): 包含累计收益率数据的DataFrame
        cumulative_returns_column (str): 累计收益率列名

    Returns:
        float: 最大回撤

    """
    # 计算净值
    equity_curve = 1 + data[cumulative_returns_column]
    # 计算累计最大值
    cumulative_max = equity_curve.cummax()
    # 计算回撤
    drawdown = (equity_curve - cumulative_max) / cumulative_max
    # 计算最大回撤
    max_drawdown = drawdown.min()
    return max_drawdown


def calculate_sharpe_ratio(
    data: pd.DataFrame,
    returns_column: str = "returns",
    risk_free_rate: float = 0.03,
    annualization_factor: int = 252,
) -> float:
    """计算夏普比率

    Args:
        data (pd.DataFrame): 包含收益率数据的DataFrame
        returns_column (str): 收益率列名
        risk_free_rate (float): 无风险利率
        annualization_factor (int): 年化因子，默认252个交易日

    Returns:
        float: 夏普比率

    """
    # 计算年化收益率
    annualized_return = data[returns_column].mean() * annualization_factor
    # 计算年化波动率
    annualized_volatility = data[returns_column].std() * np.sqrt(annualization_factor)
    # 计算夏普比率
    if annualized_volatility == 0:
        return 0.0
    sharpe_ratio = (annualized_return - risk_free_rate) / annualized_volatility
    return sharpe_ratio


def calculate_sortino_ratio(
    data: pd.DataFrame,
    returns_column: str = "returns",
    risk_free_rate: float = 0.03,
    annualization_factor: int = 252,
) -> float:
    """计算索提诺比率

    Args:
        data (pd.DataFrame): 包含收益率数据的DataFrame
        returns_column (str): 收益率列名
        risk_free_rate (float): 无风险利率
        annualization_factor (int): 年化因子，默认252个交易日

    Returns:
        float: 索提诺比率

    """
    # 计算年化收益率
    annualized_return = data[returns_column].mean() * annualization_factor
    # 计算下行波动率
    downside_returns = data[data[returns_column] < 0][returns_column]
    if len(downside_returns) == 0:
        return 0.0
    downside_volatility = downside_returns.std() * np.sqrt(annualization_factor)
    # 计算索提诺比率
    if downside_volatility == 0:
        return 0.0
    sortino_ratio = (annualized_return - risk_free_rate) / downside_volatility
    return sortino_ratio

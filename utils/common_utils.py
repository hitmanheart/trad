import json
import logging
import os
import re
import time

from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np

# 设置matplotlib中文字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False  # 解决负号显示问题


def setup_logging():
    """设置日志系统

    Returns:
        logging.Logger: 日志记录器实例
    """
    from utils.logger import Logger

    logger = Logger("common_utils")
    logger.info("日志系统初始化完成")
    return logger


def load_config():
    """加载配置文件

    Returns:
        dict: 配置字典
    """
    from config.config_validator import ConfigValidator
    from config.env_loader import config

    # 验证配置
    validator = ConfigValidator()
    is_valid, errors, validated_config = validator.validate_and_fix_config(config)

    logger = setup_logging()
    if not is_valid:
        logger.error(f"配置验证失败: {errors}")
        # 返回验证后的配置（可能已部分修复）
        return validated_config
    else:
        logger.info("配置加载并验证成功")
        return validated_config


def save_config(config, config_file="config/config.json"):
    """保存配置文件

    Args:
        config (dict): 配置字典
        config_file (str): 配置文件路径
    """
    try:
        # 确保配置目录存在
        os.makedirs(os.path.dirname(config_file), exist_ok=True)

        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=4)

        logger = logging.getLogger("common_utils")
        logger.info(f"配置文件保存成功: {config_file}")
        return True
    except Exception as e:
        logger = logging.getLogger("common_utils")
        logger.error(f"配置文件保存失败: {e}")
        return False


def timer_decorator(func):
    """计时器装饰器，用于记录函数执行时间

    Args:
        func (function): 被装饰的函数

    Returns:
        function: 装饰后的函数
    """

    def wrapper(*args, **kwargs):
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        execution_time = end_time - start_time

        logger = logging.getLogger(func.__name__)
        logger.info(f"函数 {func.__name__} 执行时间: {execution_time:.4f} 秒")
        return result

    return wrapper


def calculate_returns(data, price_column="close"):
    """计算收益率

    Args:
        data (pd.DataFrame): 包含价格数据的DataFrame
        price_column (str): 价格列名

    Returns:
        pd.DataFrame: 包含收益率的数据
    """
    data = data.copy()
    data["returns"] = data[price_column].pct_change()
    return data


def calculate_cumulative_returns(data, returns_column="returns"):
    """计算累计收益率

    Args:
        data (pd.DataFrame): 包含收益率数据的DataFrame
        returns_column (str): 收益率列名

    Returns:
        pd.DataFrame: 包含累计收益率的数据
    """
    data = data.copy()
    data["cumulative_returns"] = (1 + data[returns_column]).cumprod() - 1
    return data


def plot_equity_curve(data, cumulative_returns_column="cumulative_returns", title="净值曲线"):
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


def calculate_max_drawdown(data, cumulative_returns_column="cumulative_returns"):
    """计算最大回撤

    Args:
        data (pd.DataFrame): 包含累计收益率数据的DataFrame
        cumulative_returns_column (str): 累计收益率列名

    Returns:
        float: 最大回撤
    """
    # 计算净值
    net_value = 1 + data[cumulative_returns_column]
    # 计算累积最大值
    cumulative_max = net_value.cummax()
    # 计算回撤
    drawdown = (net_value - cumulative_max) / cumulative_max
    # 计算最大回撤
    max_drawdown = drawdown.min()
    return max_drawdown


def calculate_sharpe_ratio(data, returns_column="returns", risk_free_rate=0.03):
    """计算夏普比率

    Args:
        data (pd.DataFrame): 包含收益率数据的DataFrame
        returns_column (str): 收益率列名
        risk_free_rate (float): 无风险利率

    Returns:
        float: 夏普比率
    """
    # 计算年化收益率
    annualized_return = data[returns_column].mean() * 252
    # 计算年化波动率
    annualized_volatility = data[returns_column].std() * np.sqrt(252)
    # 计算夏普比率
    sharpe_ratio = (annualized_return - risk_free_rate) / annualized_volatility
    return sharpe_ratio


def calculate_sortino_ratio(data, returns_column="returns", risk_free_rate=0.03):
    """计算索提诺比率

    Args:
        data (pd.DataFrame): 包含收益率数据的DataFrame
        returns_column (str): 收益率列名
        risk_free_rate (float): 无风险利率

    Returns:
        float: 索提诺比率
    """
    # 计算年化收益率
    annualized_return = data[returns_column].mean() * 252
    # 计算下行波动率
    downside_returns = data[returns_column][data[returns_column] < 0]
    downside_volatility = downside_returns.std() * np.sqrt(252)
    # 计算索提诺比率
    sortino_ratio = (annualized_return - risk_free_rate) / downside_volatility
    return sortino_ratio


def create_directory(directory_path):
    """创建目录

    Args:
        directory_path (str): 目录路径

    Returns:
        bool: 是否创建成功
    """
    try:
        os.makedirs(directory_path, exist_ok=True)
        logger = logging.getLogger("common_utils")
        logger.info(f"目录创建成功: {directory_path}")
        return True
    except Exception as e:
        logger = logging.getLogger("common_utils")
        logger.error(f"目录创建失败: {e}")
        return False


def validate_symbol(symbol):
    """验证股票代码格式

    Args:
        symbol (str): 股票代码

    Returns:
        bool: 是否有效
    """
    # 简单验证，实际应用中可能需要更复杂的验证
    if not symbol or len(symbol) < 6:
        return False

    # A股股票代码格式: 6位数字 + .SH或.SZ
    pattern = r"^[0-9]{6}\.(SH|SZ)$"
    return bool(re.match(pattern, symbol))


def format_date(date_str, input_format="%Y-%m-%d", output_format="%Y%m%d"):
    """格式化日期

    Args:
        date_str (str): 日期字符串
        input_format (str): 输入格式
        output_format (str): 输出格式

    Returns:
        str: 格式化后的日期字符串
    """
    try:
        date = datetime.strptime(date_str, input_format)
        return date.strftime(output_format)
    except Exception as e:
        logger = logging.getLogger("common_utils")
        logger.error(f"日期格式化失败: {e}")
        return date_str


# 初始化日志系统
logger = setup_logging()

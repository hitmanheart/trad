"""技术指标计算函数

提供技术指标计算的便捷函数接口，作为技术指标计算器的简化封装。
"""

import pandas as pd

from .technical_indicator_calculator import TechnicalIndicatorCalculator


def get_technical_indicators(
    data: pd.DataFrame,
    indicators: list[str] | None = None,
) -> pd.DataFrame:
    """获取技术指标数据

    Args:
        data: 股票数据DataFrame，必须包含OHLCV字段
        indicators: 指标列表，如果为None则计算默认指标

    Returns:
        包含技术指标的DataFrame

    """
    if data is None or data.empty:
        return data

    calculator = TechnicalIndicatorCalculator()

    # 如果没有指定指标，使用默认指标
    if indicators is None:
        indicators = ["sma", "ema", "macd", "rsi"]

    # 构建指标配置
    indicator_configs: dict[str, dict[str, object]] = {}
    for indicator in indicators:
        if indicator == "sma":
            indicator_configs[indicator] = {"period": 20}
        elif indicator == "ema":
            indicator_configs[indicator] = {"period": 12}
        elif indicator == "macd":
            indicator_configs[indicator] = {"fast": 12, "slow": 26, "signal": 9}
        elif indicator == "rsi":
            indicator_configs[indicator] = {"period": 14}
        else:
            indicator_configs[indicator] = {}

    try:
        # 计算指标
        result = calculator.calculate_indicators(data, indicator_configs)
        return result
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        # 如果计算失败，返回原始数据
        return data

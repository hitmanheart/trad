"""波动率指标模块"""

import pandas as pd


def calculate_atr(data: pd.DataFrame, period: int = 14) -> pd.Series:
    """计算平均真实波幅(ATR)"""
    high = data["high"]
    low = data["low"]
    close = data["close"]

    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()

    return atr


def calculate_bollinger_bands(
    data: pd.DataFrame,
    period: int = 20,
    std_dev: float = 2,
) -> pd.DataFrame:
    """计算布林带"""
    sma = data["close"].rolling(window=period).mean()
    std = data["close"].rolling(window=period).std()

    upper_band = sma + (std * std_dev)
    lower_band = sma - (std * std_dev)

    return pd.DataFrame({"upper": upper_band, "middle": sma, "lower": lower_band})

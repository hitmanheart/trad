import numpy as np
import pandas as pd

from .base import BaseIndicator


class ATR(BaseIndicator):
    def calculate(self, data: pd.DataFrame, window: int = 14) -> pd.DataFrame:
        """
        Calculates the Average True Range (ATR).

        Args:
            data (pd.DataFrame): DataFrame with price data.
            window (int): The period for ATR calculation.

        Returns:
            pd.DataFrame: DataFrame with ATR column added.
        """
        if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        high_low = data["high"] - data["low"]
        high_close = np.abs(data["high"] - data["close"].shift())
        low_close = np.abs(data["low"] - data["close"].shift())

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        data[f"atr_{window}"] = tr.rolling(window=window).mean()

        return data

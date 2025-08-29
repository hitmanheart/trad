import pandas as pd

from .base import BaseIndicator


class CCI(BaseIndicator):
    def calculate(self, data: pd.DataFrame, window: int = 14) -> pd.DataFrame:
        """
        Calculates the Commodity Channel Index (CCI).

        Args:
            data (pd.DataFrame): DataFrame with price data.
            window (int): The period for CCI calculation.

        Returns:
            pd.DataFrame: DataFrame with CCI column added.
        """
        if not all(col in data.columns for col in ["high", "low", "close"]):
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        tp = (data["high"] + data["low"] + data["close"]) / 3
        ma = tp.rolling(window=window, min_periods=1).mean()
        md = tp.rolling(window=window, min_periods=1).apply(lambda x: pd.Series(x).mad())

        data[f"cci_{window}"] = (tp - ma) / (0.015 * md)

        return data

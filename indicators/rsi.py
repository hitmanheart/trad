import pandas as pd

from .base import BaseIndicator


class RSI(BaseIndicator):
    def calculate(self, data: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """
        Calculates the Relative Strength Index (RSI).

        Args:
            data (pd.DataFrame): DataFrame with price data.
            period (int): The period for RSI calculation.

        Returns:
            pd.DataFrame: DataFrame with RSI column added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        delta = data["close"].diff(1)
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)

        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()

        rs = avg_gain / avg_loss
        data[f"rsi_{period}"] = 100 - (100 / (1 + rs))

        return data

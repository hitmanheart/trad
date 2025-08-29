import pandas as pd

from .base import BaseIndicator


class Momentum(BaseIndicator):
    def calculate(self, data: pd.DataFrame, period: int = 10) -> pd.DataFrame:
        """
        Calculates the Momentum.

        Args:
            data (pd.DataFrame): DataFrame with price data.
            period (int): The period for momentum calculation.

        Returns:
            pd.DataFrame: DataFrame with Momentum column added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        data[f"momentum_{period}"] = data["close"] - data["close"].shift(period)

        return data

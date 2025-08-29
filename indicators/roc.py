import pandas as pd

from .base import BaseIndicator


class ROC(BaseIndicator):
    def calculate(self, data: pd.DataFrame, period: int = 12) -> pd.DataFrame:
        """
        Calculates the Rate of Change (ROC).

        Args:
            data (pd.DataFrame): DataFrame with price data.
            period (int): The period for ROC calculation.

        Returns:
            pd.DataFrame: DataFrame with ROC column added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        data[f"roc_{period}"] = (data["close"] - data["close"].shift(period)) / data["close"].shift(period) * 100

        return data

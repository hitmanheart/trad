import pandas as pd

from .base import BaseIndicator


class ROC(BaseIndicator):
    def __init__(self, period: int = 12):
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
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

        data[f"roc_{self.period}"] = (
            (data["close"] - data["close"].shift(self.period)) / data["close"].shift(self.period) * 100
        )

        return data

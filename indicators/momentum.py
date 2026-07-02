import pandas as pd

from .base import BaseIndicator


class Momentum(BaseIndicator):
    def __init__(self, period: int = 10, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates the Momentum.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with Momentum column added.

        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        data[f"momentum_{self.period}"] = data["close"] - data["close"].shift(self.period)

        return data

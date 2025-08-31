import pandas as pd

from .base import BaseIndicator


class KDJ(BaseIndicator):
    def __init__(self, n: int = 9, m1: int = 3, m2: int = 3, **kwargs):
        super().__init__(**kwargs)
        self.n = n
        self.m1 = m1
        self.m2 = m2

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates the KDJ indicator.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with K, D, J columns added.
        """
        if not all(col in data.columns for col in ["high", "low", "close"]):
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        low_list = data["low"].rolling(window=self.n, min_periods=1).min()
        high_list = data["high"].rolling(window=self.n, min_periods=1).max()
        rsv = (data["close"] - low_list) / (high_list - low_list).replace(0, 0.0001) * 100

        data["K"] = rsv.ewm(com=self.m1 - 1, adjust=False).mean()
        data["D"] = data["K"].ewm(com=self.m2 - 1, adjust=False).mean()
        data["J"] = 3 * data["K"] - 2 * data["D"]

        return data

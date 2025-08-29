import pandas as pd

from .base import BaseIndicator


class KDJ(BaseIndicator):
    def calculate(self, data: pd.DataFrame, n: int = 9, m1: int = 3, m2: int = 3) -> pd.DataFrame:
        """
        Calculates the KDJ indicator.

        Args:
            data (pd.DataFrame): DataFrame with price data.
            n (int): The period for RSV calculation.
            m1 (int): The period for K calculation.
            m2 (int): The period for D calculation.

        Returns:
            pd.DataFrame: DataFrame with K, D, J columns added.
        """
        if not all(col in data.columns for col in ["high", "low", "close"]):
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        low_list = data["low"].rolling(window=n, min_periods=1).min()
        high_list = data["high"].rolling(window=n, min_periods=1).max()
        rsv = (data["close"] - low_list) / (high_list - low_list).replace(0, 0.0001) * 100

        data[f"k_{n}_{m1}"] = rsv.ewm(com=m1 - 1, adjust=False).mean()
        data[f"d_{n}_{m1}_{m2}"] = data[f"k_{n}_{m1}"].ewm(com=m2 - 1, adjust=False).mean()
        data[f"j_{n}_{m1}_{m2}"] = 3 * data[f"k_{n}_{m1}"] - 2 * data[f"d_{n}_{m1}_{m2}"]

        return data

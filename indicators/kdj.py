import pandas as pd

from .base import BaseIndicator


class KDJ(BaseIndicator):
    """KDJ Indicator."""

    name = "kdj"

    def __init__(self, n: int = 9, m1: int = 3, m2: int = 3, **kwargs: object) -> None:
        """Initializes the KDJ indicator.

        Args:
            n (int): The period for the RSV calculation.
            m1 (int): The period for the K line smoothing.
            m2 (int): The period for the D line smoothing.

        """
        super().__init__(**kwargs)
        self.n = n
        self.m1 = m1
        self.m2 = m2

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates the KDJ indicator.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with K, D, J columns added.

        """
        if not all(col in data.columns for col in ["high", "low", "close"]):
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        # Calculate RSV (Raw Stochastic Value)
        low_n = data["low"].rolling(window=self.n, min_periods=1).min()
        high_n = data["high"].rolling(window=self.n, min_periods=1).max()
        denom = high_n - low_n
        rsv = (data["close"] - low_n) / denom.where(denom != 0, other=pd.NA) * 100
        rsv = rsv.fillna(0)

        # Calculate K, D, J
        k = rsv.ewm(com=self.m1 - 1, adjust=False).mean()
        d = k.ewm(com=self.m2 - 1, adjust=False).mean()
        j = 3 * k - 2 * d

        data[f"KDJ_K_{self.n}_{self.m1}"] = k
        data[f"KDJ_D_{self.n}_{self.m2}"] = d
        data[f"KDJ_J_{self.n}"] = j
        return data

import numpy as np
import pandas as pd

from .base import BaseIndicator


class Volatility(BaseIndicator):
    def __init__(self, window: int = 20, **kwargs):
        super().__init__(**kwargs)
        self.window = window

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates the Volatility.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with Volatility column added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        data[f"volatility_{self.window}"] = (
            data["close"].rolling(window=self.window).std() / data["close"].rolling(window=self.window).mean()
        )

        return data


class ParkinsonVolatility(BaseIndicator):
    def __init__(self, window: int = 20, **kwargs):
        super().__init__(**kwargs)
        self.window = window

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates the Parkinson Volatility.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with Parkinson Volatility column added.
        """
        if "high" not in data.columns or "low" not in data.columns:
            raise ValueError("Data must contain 'high' and 'low' columns.")

        log_ho_lo = np.log(data["high"] / data["low"])

        data[f"parkinson_volatility_{self.window}"] = np.sqrt(
            (1 / (4 * np.log(2))) * (log_ho_lo**2).rolling(window=self.window).mean()
        )

        return data

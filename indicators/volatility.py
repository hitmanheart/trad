import numpy as np
import pandas as pd

from .base import BaseIndicator


class Volatility(BaseIndicator):
    def calculate(self, data: pd.DataFrame, window: int = 20) -> pd.DataFrame:
        """
        Calculates the Volatility.

        Args:
            data (pd.DataFrame): DataFrame with price data.
            window (int): The period for volatility calculation.

        Returns:
            pd.DataFrame: DataFrame with Volatility column added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        data[f"volatility_{window}"] = (
            data["close"].rolling(window=window).std() / data["close"].rolling(window=window).mean()
        )

        return data


class ParkinsonVolatility(BaseIndicator):
    def calculate(self, data: pd.DataFrame, window: int = 20) -> pd.DataFrame:
        """
        Calculates the Parkinson Volatility.

        Args:
            data (pd.DataFrame): DataFrame with price data.
            window (int): The period for volatility calculation.

        Returns:
            pd.DataFrame: DataFrame with Parkinson Volatility column added.
        """
        if "high" not in data.columns or "low" not in data.columns:
            raise ValueError("Data must contain 'high' and 'low' columns.")

        log_ho_lo = np.log(data["high"] / data["low"])

        data[f"parkinson_volatility_{window}"] = np.sqrt(
            (1 / (4 * np.log(2))) * (log_ho_lo**2).rolling(window=window).mean()
        )

        return data

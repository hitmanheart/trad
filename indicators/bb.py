import pandas as pd

from .base import BaseIndicator


class BB(BaseIndicator):
    def calculate(self, data: pd.DataFrame, window: int = 20, num_std: int = 2) -> pd.DataFrame:
        """
        Calculates Bollinger Bands.

        Args:
            data (pd.DataFrame): DataFrame with price data.
            window (int): Rolling window size.
            num_std (int): Number of standard deviations.

        Returns:
            pd.DataFrame: DataFrame with BB columns added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        rolling_mean = data["close"].rolling(window=window).mean()
        rolling_std = data["close"].rolling(window=window).std()

        data[f"bb_upper_{window}_{num_std}"] = rolling_mean + (rolling_std * num_std)
        data[f"bb_middle_{window}_{num_std}"] = rolling_mean
        data[f"bb_lower_{window}_{num_std}"] = rolling_mean - (rolling_std * num_std)

        return data

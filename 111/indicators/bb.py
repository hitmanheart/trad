import pandas as pd

from .base import BaseIndicator


class BB(BaseIndicator):
    def __init__(self, window: int = 20, num_std: int = 2, **kwargs):
        super().__init__(**kwargs)
        self.window = window
        self.num_std = num_std

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates Bollinger Bands.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with BB columns added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        rolling_mean = data["close"].rolling(window=self.window).mean()
        rolling_std = data["close"].rolling(window=self.window).std()

        data[f"bb_upper_{self.window}_{self.num_std}"] = rolling_mean + (rolling_std * self.num_std)
        data[f"bb_middle_{self.window}_{self.num_std}"] = rolling_mean
        data[f"bb_lower_{self.window}_{self.num_std}"] = rolling_mean - (rolling_std * self.num_std)

        return data

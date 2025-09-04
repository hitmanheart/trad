import pandas as pd

from .base import BaseIndicator


class RSI(BaseIndicator):
    """
    Represents the Relative Strength Index (RSI) indicator.
    """

    def __init__(self, period: int = 14, **kwargs):
        """
        Initializes the RSI indicator.

        Args:
            period (int): The period for RSI calculation.
            **kwargs: Additional keyword arguments.
        """
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates the Relative Strength Index (RSI).

        Args:
            data (pd.DataFrame): DataFrame with price data, must contain 'close'.

        Returns:
            pd.DataFrame: DataFrame with RSI column added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        delta = data["close"].diff()

        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)

        # Use exponential moving average for a smoother RSI
        avg_gain = gain.ewm(com=self.period - 1, min_periods=self.period).mean()
        avg_loss = loss.ewm(com=self.period - 1, min_periods=self.period).mean()

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        data[f"rsi_{self.period}"] = rsi
        return data

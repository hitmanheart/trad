import logging

import pandas as pd

from .base import BaseIndicator


class ATR(BaseIndicator):
    """Average True Range (ATR) indicator."""

    def __init__(self, period: int = 14, **kwargs):
        """Initialize the ATR indicator.

        Args:
            period (int): The period for calculating the ATR.

        """
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates the Average True Range (ATR).

        Args:
            data (pd.DataFrame): DataFrame with 'high', 'low', and 'close' columns.

        Returns:
            pd.DataFrame: DataFrame with ATR column added.

        """
        logging.info(
            f"ATR: Calculating with period {self.period}. In columns: {list(data.columns)}",
        )
        if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        high_low = data["high"] - data["low"]
        high_close = (data["high"] - data["close"].shift()).abs()
        low_close = (data["low"] - data["close"].shift()).abs()

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(window=self.period).mean()

        df = pd.DataFrame(data)
        df["atr"] = atr

        logging.info(f"ATR: Calculation complete. Out columns: {list(df.columns)}")
        return df

import logging

import numpy as np
import pandas as pd

from .base import BaseIndicator


class CCI(BaseIndicator):
    def __init__(self, period: int = 14, **kwargs):
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates the Commodity Channel Index (CCI).

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with CCI column added.
        """
        if not all(col in data.columns for col in ["high", "low", "close"]):
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        logging.info(f"CCI: Calculating with period {self.period}. In columns: {list(data.columns)}")

        df = data.copy()  # work on a copy
        tp = (df["high"] + df["low"] + df["close"]) / 3
        ma = tp.rolling(window=self.period, min_periods=1).mean()
        # The .mad() function is deprecated. Replace with a lambda that calculates mean absolute deviation.
        md = tp.rolling(window=self.period, min_periods=1).apply(lambda x: np.mean(np.abs(x - np.mean(x))), raw=True)

        # Handle division by zero
        cci_denominator = 0.015 * md
        # Replace 0 with a small number to avoid division by zero errors
        df["CCI"] = (tp - ma) / cci_denominator.replace(0, 1e-9)

        logging.info(f"CCI: Calculation complete. Out columns: {list(df.columns)}")
        return df

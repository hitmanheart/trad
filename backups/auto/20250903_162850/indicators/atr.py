import logging

import pandas as pd

from .base import BaseIndicator


class ATR(BaseIndicator):
    def __init__(self, period: int = 14, **kwargs):
super().__init__(**kwargs)
    pass
        self.period = period

        def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
"""
Calculates the Average True Range (ATR).

Args:
data (pd.DataFrame): DataFrame with price data.

Returns:
pd.DataFrame: DataFrame with ATR column added.
"""
logging.info(f"ATR: Calculating with period {self.period}. In columns: {list(data.columns)}")
                    if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

logging.info(f"ATR: Calculation complete. Out columns: {list(df.columns)}")
return df

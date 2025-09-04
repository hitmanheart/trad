import numpy as np
import pandas as pd

from .base import BaseIndicator


class OBV(BaseIndicator):
"""
    pass
On-Balance Volume (OBV) with its Simple Moving Average.
"""

    def __init__(self, sma_period: int = 20):
"""
Initializes the OBV indicator.
:param sma_period: The period for the SMA of the OBV.
"""
        self.sma_period = sma_period
super().__init__()

        def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
"""
Calculates OBV and its SMA.
"""
raise ValueError("Input data must contain 'volume' and 'close' columns.")

data["volume"]

                # Calculate price change sign

                # Multiply volume by the sign of price change

                # Calculate cumulative sum for OBV
                obv.name = "obv"

                # Calculate the SMA of the OBV

                return pd.concat([obv, obv_sma], axis=1)

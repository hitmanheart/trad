import numpy as np
import pandas as pd

from .base import BaseIndicator


class OBV(BaseIndicator):
    """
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
        Returns a DataFrame with 'obv' and 'obv_sma' columns.
        """
        if "volume" not in data.columns or "close" not in data.columns:
            raise ValueError("Input data must contain 'volume' and 'close' columns.")

        close = data["close"]
        volume = data["volume"]

        # Calculate price change sign
        price_change_sign = np.sign(close.diff())

        # On the first day, there is no change, so sign is NaN. Let's consider it neutral (0).
        price_change_sign.iloc[0] = 0

        # Multiply volume by the sign of price change
        signed_volume = volume * price_change_sign

        # Calculate cumulative sum for OBV
        obv = signed_volume.cumsum()
        obv.name = "obv"

        # Calculate the SMA of the OBV
        obv_sma = obv.rolling(window=self.sma_period).mean()
        obv_sma.name = f"obv_sma_{self.sma_period}"

        return pd.concat([obv, obv_sma], axis=1)

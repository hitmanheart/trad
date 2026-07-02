from typing import cast

import numpy as np
import pandas as pd

from .base import BaseIndicator


class OBV(BaseIndicator):
    """On-Balance Volume (OBV) with its Simple Moving Average."""

    def __init__(self, sma_period: int = 20, **kwargs: object) -> None:
        """Initializes the OBV indicator.
        :param sma_period: The period for the SMA of the OBV.
        """
        super().__init__(**kwargs)
        self.sma_period = sma_period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates OBV and its SMA."""
        if "volume" not in data.columns or "close" not in data.columns:
            raise ValueError("Input data must contain 'volume' and 'close' columns.")

        # Calculate price change sign
        price_change_sign = np.sign(data["close"].diff()).fillna(0)

        # Multiply volume by the sign of price change
        obv_values = data["volume"] * price_change_sign

        # Calculate cumulative sum for OBV
        obv = obv_values.cumsum()
        obv.name = "obv"

        # Calculate the SMA of the OBV
        obv_sma = obv.rolling(window=self.sma_period).mean()
        obv_sma.name = f"obv_sma_{self.sma_period}"

        return cast(pd.DataFrame, pd.concat([obv, obv_sma], axis=1))

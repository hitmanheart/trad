import logging

import pandas as pd

from .base import BaseIndicator


class ATR(BaseIndicator):
    """Average True Range (ATR) indicator."""

    def __init__(self, period: int = 14, **kwargs: object) -> None:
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
        logger = logging.getLogger(__name__)
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "ATR: calculate period=%s in_cols=%s",
                self.period,
                list(getattr(data, "columns", [])),
            )
        if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        high_low = data["high"] - data["low"]
        high_close = (data["high"] - data["close"].shift()).abs()
        low_close = (data["low"] - data["close"].shift()).abs()

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(window=self.period).mean()

        # Mutate in-place to avoid copy overhead (consistent with most indicators in this repo).
        data["atr"] = atr
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("ATR: done out_cols=%s", list(getattr(data, "columns", [])))
        return data

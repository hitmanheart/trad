import logging

import numpy as np
import pandas as pd

from .base import BaseIndicator

logger = logging.getLogger(__name__)


class CCI(BaseIndicator):
    """Commodity Channel Index (CCI) Indicator."""

    def __init__(self, period: int = 14, **kwargs: object) -> None:
        """Initializes the CCI indicator.

        Args:
            period (int): The period for CCI calculation.

        """
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates the Commodity Channel Index (CCI).

        Args:
            data (pd.DataFrame): DataFrame with price data,
                               must contain 'high', 'low', and 'close' columns.

        Returns:
            pd.DataFrame: DataFrame with CCI column added.

        """
        if not all(col in data.columns for col in ["high", "low", "close"]):
            raise ValueError("Data must contain 'high', 'low', and 'close' columns.")

        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "CCI: calculate period=%s in_cols=%s",
                self.period,
                list(getattr(data, "columns", [])),
            )

        typical_price = (data["high"] + data["low"] + data["close"]) / 3
        mean_deviation = typical_price.rolling(window=self.period).apply(
            lambda x: np.mean(np.abs(x - x.mean())),
        )

        # Handle division by zero
        # Replace 0 with a small number to avoid division by zero errors
        mean_deviation = mean_deviation.replace(0, 1e-9)

        cci = (typical_price - typical_price.rolling(window=self.period).mean()) / (
            0.015 * mean_deviation
        )

        # Mutate in-place to avoid copy overhead (consistent with RSI/BB/MACD/WR).
        data[f"cci_{self.period}"] = cci
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("CCI: done out_cols=%s", list(getattr(data, "columns", [])))
        return data

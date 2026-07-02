import pandas as pd

from .base import BaseIndicator


class ROC(BaseIndicator):
    """Rate of Change (ROC) indicator."""

    def __init__(self, period: int = 12, **kwargs: object) -> None:
        """Initialize the ROC indicator.

        Args:
            period (int): The period for calculating the ROC.

        """
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates the Rate of Change (ROC).

        Args:
            data (pd.DataFrame): DataFrame with 'close' column.

        Returns:
            pd.DataFrame: DataFrame with ROC column added.

        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        previous_close = data["close"].shift(self.period)
        data["roc"] = (
            (data["close"] - previous_close) / previous_close.where(previous_close != 0, other=pd.NA)
        ) * 100

        return data

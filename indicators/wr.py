import pandas as pd

from indicators.base import BaseIndicator


class WilliamsR(BaseIndicator):
    """
    Williams %R (WR) Indicator.
    """

    def __init__(self, period: int = 14):
        """
        Initializes the Williams %R indicator.
        :param period: The look-back period.
        """
        self.period = period
        super().__init__()

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates Williams %R.
        Returns a DataFrame with the 'wr' column.
        """
        if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
            raise ValueError("Input data must contain 'high', 'low', and 'close' columns.")

        high = data["high"].rolling(window=self.period).max()
        low = data["low"].rolling(window=self.period).min()

        wr = -100 * (high - data["close"]) / (high - low)

        result_df = pd.DataFrame({f"wr_{self.period}": wr})

        return result_df

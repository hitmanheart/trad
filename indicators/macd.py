import pandas as pd

from .base import BaseIndicator


class MACD(BaseIndicator):
    def __init__(self, fast_period: int = 12, slow_period: int = 26, signal_period: int = 9, **kwargs):
        super().__init__(**kwargs)
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.signal_period = signal_period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates Moving Average Convergence Divergence (MACD).

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with MACD columns added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        ema_fast = data["close"].ewm(span=self.fast_period, adjust=False).mean()
        ema_slow = data["close"].ewm(span=self.slow_period, adjust=False).mean()

        data[f"dif_{self.fast_period}_{self.slow_period}"] = ema_fast - ema_slow
        data[f"dea_{self.fast_period}_{self.slow_period}_{self.signal_period}"] = (
            data[f"dif_{self.fast_period}_{self.slow_period}"].ewm(span=self.signal_period, adjust=False).mean()
        )
        data[f"macd_{self.fast_period}_{self.slow_period}_{self.signal_period}"] = (
            data[f"dif_{self.fast_period}_{self.slow_period}"]
            - data[f"dea_{self.fast_period}_{self.slow_period}_{self.signal_period}"]
        ) * 2

        return data

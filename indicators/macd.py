import pandas as pd

from .base import BaseIndicator


class MACD(BaseIndicator):
    """Moving Average Convergence Divergence (MACD) Indicator."""

    def __init__(
        self,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
        **kwargs: object,
    ) -> None:
        """Initializes the MACD indicator.

        Args:
            fast_period (int): The period for the fast EMA.
            slow_period (int): The period for the slow EMA.
            signal_period (int): The period for the signal line EMA.

        """
        super().__init__(**kwargs)
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.signal_period = signal_period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates Moving Average Convergence Divergence (MACD).

        Args:
            data (pd.DataFrame): DataFrame with price data, must contain a 'close' column.

        Returns:
            pd.DataFrame: DataFrame with MACD columns added (DIF, DEA, MACD).

        """
        if "close" not in data.columns:
            raise ValueError("Data must contain a 'close' column.")

        # Calculate Fast and Slow EMAs
        ema_fast = data["close"].ewm(span=self.fast_period, adjust=False).mean()
        ema_slow = data["close"].ewm(span=self.slow_period, adjust=False).mean()

        # Calculate DIF (MACD Line)
        dif_col = f"dif_{self.fast_period}_{self.slow_period}"
        # Use .loc to avoid pandas SettingWithCopyWarning when `data` is a slice.
        data.loc[:, dif_col] = ema_fast - ema_slow

        # Calculate DEA (Signal Line)
        dea_col = f"dea_{self.fast_period}_{self.slow_period}_{self.signal_period}"
        data.loc[:, dea_col] = data[dif_col].ewm(span=self.signal_period, adjust=False).mean()

        # Calculate MACD (Histogram)
        macd_col = f"macd_{self.fast_period}_{self.slow_period}_{self.signal_period}"
        data.loc[:, macd_col] = (data[dif_col] - data[dea_col]) * 2

        return data

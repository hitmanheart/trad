import pandas as pd

from .base import BaseIndicator


class MACD(BaseIndicator):
    def calculate(
        self, data: pd.DataFrame, fast_period: int = 12, slow_period: int = 26, signal_period: int = 9
    ) -> pd.DataFrame:
        """
        Calculates Moving Average Convergence Divergence (MACD).

        Args:
            data (pd.DataFrame): DataFrame with price data.
            fast_period (int): Fast EMA period.
            slow_period (int): Slow EMA period.
            signal_period (int): Signal line EMA period.

        Returns:
            pd.DataFrame: DataFrame with MACD columns added.
        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        ema_fast = data["close"].ewm(span=fast_period, adjust=False).mean()
        ema_slow = data["close"].ewm(span=slow_period, adjust=False).mean()

        data[f"dif_{fast_period}_{slow_period}"] = ema_fast - ema_slow
        data[f"dea_{fast_period}_{slow_period}_{signal_period}"] = (
            data[f"dif_{fast_period}_{slow_period}"].ewm(span=signal_period, adjust=False).mean()
        )
        data[f"macd_{fast_period}_{slow_period}_{signal_period}"] = (
            data[f"dif_{fast_period}_{slow_period}"] - data[f"dea_{fast_period}_{slow_period}_{signal_period}"]
        ) * 2

        return data

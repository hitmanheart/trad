import pandas as pd
import talib

from indicators.base import BaseIndicator


class SMA(BaseIndicator):
    def __init__(self, period: int = 20, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        result = pd.DataFrame(index=data.index)
        close_series = pd.to_numeric(data["close"], errors="coerce")
        close_values = close_series.to_numpy(dtype="float64", copy=False)
        result[f"sma_{self.period}"] = talib.SMA(close_values, timeperiod=self.period)
        return result

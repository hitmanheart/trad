import pandas as pd
import talib

from indicators.base import BaseIndicator


class SMA(BaseIndicator):
    def __init__(self, period: int = 20, **kwargs):
        super().__init__(**kwargs)
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        result = pd.DataFrame(index=data.index)
        result[f"sma_{self.period}"] = talib.SMA(data["close"], timeperiod=self.period)
        return result

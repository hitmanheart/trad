import pandas as pd

from indicators.base import BaseIndicator


class ATRStopLoss(BaseIndicator):
    def __init__(self, atr_period: int = 14, multiplier: float = 2.0):
        self.atr_period = atr_period
        self.multiplier = multiplier

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        # ATR calculation is expected to be done in DataProcessor
        # This class just uses the pre-calculated ATR
        atr_col = f"atr_{self.atr_period}"
        if atr_col not in data.columns:
            raise ValueError(f"{atr_col} not found in data. Please calculate ATR first.")

        stop_loss_price = data["close"] - (data[atr_col] * self.multiplier)
        data[f"atr_stop_loss_{self.atr_period}_{self.multiplier}"] = stop_loss_price
        return data


class TrailingStopLoss(BaseIndicator):
    def __init__(self, percentage: float = 0.05):
        self.percentage = percentage

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        # This is a simplified version. A real trailing stop loss is stateful.
        stop_loss_price = data["close"] * (1 - self.percentage)
        data[f"trailing_stop_loss_{self.percentage}"] = stop_loss_price
        return data

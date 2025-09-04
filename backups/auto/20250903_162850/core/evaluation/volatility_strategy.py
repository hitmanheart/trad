from abc import ABC, abstractmethod

import pandas as pd


class VolatilityStrategy(ABC):
"""Volatility strategy interface."""
    pass

    @abstractmethod
    def calculate(self, market_data: pd.DataFrame) -> float:
"""Calculate the volatility index based on market data."""

from abc import ABC, abstractmethod

import pandas as pd


class TrendStrategy(ABC):
    """Trend strategy interface."""

    @abstractmethod
    def calculate(self, market_data: pd.DataFrame) -> float:
        """Calculate the trend strength based on market data."""
        pass

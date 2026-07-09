from collections.abc import Mapping

import numpy as np
import pandas as pd

TradeRow = Mapping[str, object]


def _float_or_default(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    try:
        if isinstance(value, str):
            return float(value)
    except ValueError:
        return default
    return default


class PerformanceAnalyzer:
    """A class to analyze the performance of a trading strategy."""

    def __init__(
        self,
        daily_history: pd.DataFrame,
        trade_history: list[TradeRow],
        initial_capital: float,
    ) -> None:
        """Initializes the PerformanceAnalyzer.

        Args:
            daily_history (pd.DataFrame): A DataFrame with daily portfolio values.
                                          Expected columns: 'timestamp', 'total_value'.
            trade_history: A list of trade rows.
            initial_capital (float): The initial capital.

        """
        self.daily_history = daily_history
        self.trade_history = trade_history
        self.initial_capital = initial_capital
        if not self.daily_history.empty:
            self.returns = self.daily_history["total_value"].pct_change().dropna()
        else:
            self.returns = pd.Series(dtype=float)

    def calculate_total_return(self) -> float:
        """Calculates the total return."""
        if self.daily_history.empty:
            return 0.0
        total_return = (self.daily_history["total_value"].iloc[-1] / self.initial_capital) - 1
        return total_return

    def calculate_sharpe_ratio(self, risk_free_rate: float = 0.0) -> float:
        """Calculates the Sharpe ratio."""
        if self.returns.empty or self.returns.std() == 0:
            return 0.0
        excess_returns = self.returns - risk_free_rate / 252  # Assuming daily returns
        if excess_returns.std() == 0:
            return 0.0
        return np.sqrt(252) * excess_returns.mean() / excess_returns.std()

    def calculate_max_drawdown(self) -> float:
        """Calculates the maximum drawdown."""
        if self.daily_history.empty:
            return 0.0
        cumulative_returns = (1 + self.returns).cumprod()
        peak = cumulative_returns.expanding(min_periods=1).max()
        drawdown = (cumulative_returns - peak) / peak
        return drawdown.min()

    def calculate_win_rate(self) -> float:
        """Calculates the win rate from trades."""
        if not self.trade_history:
            return 0.0
        wins = 0
        for trade in self.trade_history:
            # Assuming 'pnl' is a field in the trade dictionary
            if _float_or_default(trade.get("pnl")) > 0:
                wins += 1
        return wins / len(self.trade_history)

    def calculate_calmar_ratio(self) -> float:
        """Calculates the Calmar ratio."""
        total_return = self.calculate_total_return()
        max_drawdown = self.calculate_max_drawdown()
        if max_drawdown == 0:
            return 0.0
        return total_return / abs(max_drawdown)

    def run_analysis(self) -> dict[str, float]:
        """Runs all performance calculations and returns a dictionary of metrics."""
        if self.daily_history.empty:
            return {
                "total_return": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,
                "calmar_ratio": 0.0,
                "trade_count": 0,
            }

        analysis = {
            "total_return": self.calculate_total_return(),
            "sharpe_ratio": self.calculate_sharpe_ratio(),
            "max_drawdown": self.calculate_max_drawdown(),
            "win_rate": self.calculate_win_rate(),
            "calmar_ratio": self.calculate_calmar_ratio(),
            "trade_count": len(self.trade_history),
        }

        return analysis

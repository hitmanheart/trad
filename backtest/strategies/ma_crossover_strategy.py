from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

import pandas as pd


@dataclass(frozen=True)
class MACrossoverParams:
    symbol: str
    short_window: int = 5
    long_window: int = 20
    target_position: float = 1.0


class MovingAverageCrossoverStrategy:
    """Minimal long-only MA crossover strategy for daily backtests.

    Contract:
    - Uses only data available up to timestamp (inclusive).
    - Returns target position weights as {symbol: weight}.
    """

    def __init__(self, params: MACrossoverParams) -> None:
        self.params = params
        self.name = "MovingAverageCrossoverStrategy"

    def generate_signals(
        self,
        timestamp: datetime,  # noqa: ARG002 - kept for BaseStrategy compatibility
        market_snapshot: Mapping[str, object],  # noqa: ARG002
        market_data: pd.DataFrame,
    ) -> dict[str, float]:
        symbol = str(self.params.symbol)
        short_window = max(2, int(self.params.short_window))
        long_window = max(short_window + 1, int(self.params.long_window))

        if market_data is None or market_data.empty:
            return {symbol: 0.0}
        if "close" not in market_data.columns:
            return {symbol: 0.0}
        if len(market_data) < long_window:
            return {symbol: 0.0}

        close = pd.to_numeric(market_data["close"], errors="coerce").dropna()
        if len(close) < long_window:
            return {symbol: 0.0}

        short_ma = float(close.rolling(window=short_window).mean().iloc[-1])
        long_ma = float(close.rolling(window=long_window).mean().iloc[-1])

        target = float(self.params.target_position)
        if target <= 0.0:
            return {symbol: 0.0}
        target = min(target, 1.0)

        return {symbol: target if short_ma > long_ma else 0.0}


__all__ = ["MACrossoverParams", "MovingAverageCrossoverStrategy"]

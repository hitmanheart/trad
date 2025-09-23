"""
Trader Manager Module
"""

from typing import Any

from strategies.base_trader import BaseTrader


class TraderManager:
    """Manages multiple traders and their lifecycle."""

    def __init__(self):
        self.traders: dict[str, BaseTrader] = {}
        self.is_initialized = False

    def add_trader(self, trader_id: str, trader: BaseTrader) -> None:
        """Add a trader to the manager.

        Args:
            trader_id: Unique identifier for the trader
            trader: The trader instance to add
        """
        self.traders[trader_id] = trader

    def remove_trader(self, trader_id: str) -> bool:
        """Remove a trader from the manager.

        Args:
            trader_id: The ID of the trader to remove

        Returns:
            True if trader was removed, False if not found
        """
        if trader_id in self.traders:
            del self.traders[trader_id]
            return True
        return False

    def get_trader(self, trader_id: str) -> BaseTrader | None:
        """Get a trader by ID.

        Args:
            trader_id: The ID of the trader to retrieve

        Returns:
            The trader instance or None if not found
        """
        return self.traders.get(trader_id)

    def get_all_traders(self) -> dict[str, BaseTrader]:
        """Get all traders.

        Returns:
            A copy of the traders dictionary
        """
        return self.traders.copy()

    def initialize_all_traders(self, market_data: Any) -> None:
        """Initialize all traders with market data.

        Args:
            market_data: Market data to initialize traders with
        """
        for trader in self.traders.values():
            trader.initialize(market_data)
        self.is_initialized = True

    def execute_all_traders(self, market_data: Any) -> dict[str, Any]:
        """Execute all traders with current market data.

        Args:
            market_data: Current market data

        Returns:
            Dictionary of execution results keyed by trader ID
        """
        results = {}
        for trader_id, trader in self.traders.items():
            try:
                results[trader_id] = trader.execute(market_data)
            except Exception as e:
                results[trader_id] = {"error": str(e)}
        return results

    def reset_all_traders(self) -> None:
        """Reset all traders to their initial state."""
        for trader in self.traders.values():
            trader.reset()

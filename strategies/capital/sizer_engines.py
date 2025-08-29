from abc import ABC, abstractmethod

import numpy as np
import pandas as pd

from scipy.optimize import minimize


class AbstractPositionSizer(ABC):
    """
    The AbstractPositionSizer class is an abstract base class (ABC) that
    defines the interface for all position sizer classes.
    """

    @abstractmethod
    def size_order(self, portfolio, initial_order, market_data):
        """
        This method is responsible for sizing the order.
        """
        raise NotImplementedError("Should implement size_order()")


class FixedPositionSizer(AbstractPositionSizer):
    """
    The FixedPositionSizer class is a simple position sizer that
    returns a fixed quantity of shares for each order.
    """

    def __init__(self, default_quantity=100):
        self.default_quantity = default_quantity

    def size_order(self, portfolio, initial_order, market_data):
        """
        This method returns a fixed quantity of shares for each order.
        """
        initial_order.quantity = self.default_quantity
        return initial_order


class RiskParityPositionSizer(AbstractPositionSizer):
    """
    The RiskParityPositionSizer class calculates the order quantity based on the risk parity principle.
    It aims to allocate risk equally among all assets in the portfolio.
    """

    def __init__(self, lookback_days=20):
        self.lookback_days = lookback_days

    def _calculate_volatility(self, asset_id, date, market_data):
        """
        Calculates the historical volatility for a given asset.
        """
        hist_data = market_data.get_history_for_symbol(asset_id, date, self.lookback_days)
        if hist_data is not None and not hist_data.empty:
            returns = hist_data[market_data.price_field].pct_change().dropna()
            if len(returns) > 1:
                return returns.std()
        return np.nan

    def _risk_parity_weights(self, cov_matrix):
        """
        Calculates the weights for a risk parity portfolio.
        """
        num_assets = cov_matrix.shape[0]
        x0 = np.ones(num_assets) / num_assets

        def objective(weights):
            portfolio_variance = weights.T @ cov_matrix @ weights
            risk_contributions = (weights * (cov_matrix @ weights)) / portfolio_variance
            return np.sum((risk_contributions - risk_contributions.mean()) ** 2)

        constraints = {"type": "eq", "fun": lambda weights: np.sum(weights) - 1}
        bounds = tuple((0, 1) for _ in range(num_assets))
        result = minimize(objective, x0, method="SLSQP", bounds=bounds, constraints=constraints)

        if result.success:
            return result.x
        else:
            return x0  # Fallback to equal weights

    def size_order(self, portfolio, initial_order, market_data):
        """
        Sizes the order based on risk parity.
        This is a simplified example and might need adjustments for a real-world scenario.
        """
        date = initial_order.timestamp
        all_assets = list(portfolio.positions.keys()) + [initial_order.symbol]
        all_assets = sorted(list(set(all_assets)))

        returns_list = []
        for asset in all_assets:
            hist_data = market_data.get_history_for_symbol(asset, date, self.lookback_days)
            if hist_data is not None and not hist_data.empty:
                returns = hist_data[market_data.price_field].pct_change().dropna()
                returns.name = asset
                returns_list.append(returns)

        if not returns_list:
            initial_order.quantity = 0
            return initial_order

        returns_df = pd.concat(returns_list, axis=1).dropna()
        if returns_df.shape[1] < len(all_assets):
            # Not enough data for all assets, fallback or handle
            initial_order.quantity = 0
            return initial_order

        cov_matrix = returns_df.cov()
        weights = self._risk_parity_weights(cov_matrix)
        asset_weights = pd.Series(weights, index=returns_df.columns)

        target_weight = asset_weights.get(initial_order.symbol, 0)
        if target_weight > 0:
            target_value = portfolio.total_value * target_weight
            last_price = market_data.get_snapshot(date).get(initial_order.symbol, {}).get(market_data.price_field)
            if last_price and last_price > 0:
                target_quantity = target_value / last_price
                current_quantity = portfolio.positions.get(initial_order.symbol, 0)
                initial_order.quantity = int(target_quantity - current_quantity)
            else:
                initial_order.quantity = 0
        else:
            initial_order.quantity = 0

        return initial_order

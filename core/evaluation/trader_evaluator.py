from typing import Any

import numpy as np


class TraderEvaluator:
    """
    Evaluates the performance of a single trader based on their historical performance metrics.
    """

    def __init__(self, reward_mechanism):
        """
        Initializes the TraderEvaluator.

        Args:
            reward_mechanism: An object with a `calculate_reward` method that takes a performance dictionary
                              and returns a numerical reward score.
        """
        self.reward_mechanism = reward_mechanism
        self.metrics_history: dict[str, list[dict[str, Any]]] = {}

    def evaluate_trader(
        self, trader_id: str, performance_history: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Evaluates a trader based on a list of performance records.

        Args:
            trader_id (str): The unique identifier for the trader.
            performance_history (List[Dict[str, Any]]): A list of dictionaries, where each dictionary
                                                     represents a performance record for a single period.

        Returns:
            Dict[str, Any]: A dictionary containing aggregated evaluation metrics. Returns an empty dict
                            if the performance history is empty.
        """
        if not performance_history:
            return {}

        # --- Calculate core evaluation metrics ---
        reward_scores = [self.reward_mechanism.calculate_reward(p) for p in performance_history]
        avg_reward = np.mean(reward_scores)
        reward_std_dev = np.std(reward_scores)

        # Calculate trend of reward scores
        reward_trend = 0.0
        if len(reward_scores) > 1:
            # Fit a linear trend line (degree 1 polynomial)
            coeffs = np.polyfit(range(len(reward_scores)), reward_scores, 1)
            reward_trend = coeffs[0]  # The slope of the line

        # --- Aggregate performance metrics from history ---
        # Assumes all records have the same keys. Extracts all values for each key.
        aggregated_metrics = {
            key: np.mean([record[key] for record in performance_history if key in record])
            for key in performance_history[0]
        }

        evaluation_summary = {
            "trader_id": trader_id,
            "avg_reward": avg_reward,
            "reward_std_dev": reward_std_dev,
            "reward_trend": reward_trend,
            "aggregated_performance": aggregated_metrics,
            "num_evaluations": len(performance_history),
        }

        # Record this evaluation
        if trader_id not in self.metrics_history:
            self.metrics_history[trader_id] = []
        self.metrics_history[trader_id].append(evaluation_summary)

        return evaluation_summary

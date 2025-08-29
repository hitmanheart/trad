import numpy as np
from typing import List, Dict, Any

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
        self.metrics_history: Dict[str, List[Dict[str, Any]]] = {}

    def evaluate_trader(self, trader_id: str, performance_history: List[Dict[str, Any]]) -> Dict[str, Any]:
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

        reward_scores = [self.reward_mechanism.calculate_reward(record) for record in performance_history]
        
        # --- Calculate core evaluation metrics ---
        avg_reward_score = np.mean(reward_scores)
        reward_stability = np.std(reward_scores) if len(reward_scores) > 1 else 0.0

        # Calculate trend of reward scores
        if len(reward_scores) > 1:
            x = np.arange(len(reward_scores))
            y = np.array(reward_scores)
            # Fit a linear trend line (degree 1 polynomial)
            coeffs = np.polyfit(x, y, 1)
            performance_trend = coeffs[0]  # The slope of the line
        else:
            performance_trend = 0.0

        # --- Aggregate performance metrics from history ---
        # Assumes all records have the same keys. Extracts all values for each key.
        aggregated_metrics = {
            key: np.mean([record[key] for record in performance_history])
            for key in performance_history[0]
        }

        evaluation_summary = {
            "avg_reward_score": avg_reward_score,
            "reward_stability": reward_stability,
            "performance_trend": performance_trend,
            "num_evaluations": len(performance_history),
            **{f"avg_{key}": value for key, value in aggregated_metrics.items()}
        }
        
        # Record this evaluation
        if trader_id not in self.metrics_history:
            self.metrics_history[trader_id] = []
        self.metrics_history[trader_id].append(evaluation_summary)

        return evaluation_summary
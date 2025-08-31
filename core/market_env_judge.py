"""
Market Environment Judge - Simplified implementation
KMeans + Rule-based engine for market state classification
"""

from typing import Dict, Literal

import numpy as np

try:
    from sklearn.cluster import KMeans
except ImportError:
    # Fallback implementation when sklearn is not available
    KMeans = None

MarketState = Literal["bull", "bear", "sideways", "volatile"]


class MarketEnvJudge:
    """Market Environment Judge - Simplified version without Transformer dependency"""

    def __init__(self, kmeans_clusters: int = 4, freq: str = "D"):
        """
        Initialize market environment judge (KMeans + simple rule engine)

        Args:
            kmeans_clusters: Number of KMeans clusters
            freq: Data frequency daily or minute15
        """
        self.kmeans = KMeans(n_clusters=kmeans_clusters, random_state=42) if KMeans else None
        self.freq = freq
        self.state_map = {0: "bull", 1: "bear", 2: "sideways", 3: "volatile"}

    def predict_state(self, market_data: np.ndarray) -> Dict[str, str]:
        """
        Predict market environment state (simplified version)

        Args:
            market_data: Market data with shape (n_timesteps, n_features)

        Returns:
            Dict containing state and metrics
        """
        if len(market_data) < 20:
            return {"state": "sideways", "reason": "Insufficient data, using fallback strategy", "freq": self.freq}

        # Calculate price momentum
        price_change = (market_data[-1, 3] - market_data[-20, 3]) / market_data[-20, 3]
        volatility = np.std(market_data[-20:, 3])

        # Simple rule engine
        if price_change > 0.05 and volatility < 0.02:
            state = "bull"
        elif price_change < -0.05 and volatility < 0.02:
            state = "bear"
        elif volatility > 0.05:
            state = "volatile"
        else:
            state = "sideways"

        return {"state": state, "price_change": float(price_change), "volatility": float(volatility), "freq": self.freq}

    def get_fallback_strategy(self) -> MarketState:
        """Get fallback strategy - return when model fails"""
        return "sideways"

    def save_model(self, path: str):
        """Save model with versioning"""
        if self.kmeans is None:
            return

        try:
            import joblib

            joblib.dump({"kmeans": self.kmeans, "version": "v0.1.0"}, path)
        except ImportError:
            np.save(path, {"kmeans": None, "version": "v0.1.0"})

    def load_model(self, path: str):
        """Load model"""
        try:
            import joblib

            checkpoint = joblib.load(path)
            self.kmeans = checkpoint.get("kmeans")
        except (ImportError, FileNotFoundError):
            self.kmeans = None


# Quick test interface
def quick_test():
    """Quick interface validation"""
    judge = MarketEnvJudge()
    dummy_data = np.random.randn(100, 5)  # Mock OHLCV data
    result = judge.predict_state(dummy_data)
    print(f"Market state: {result['state']}")
    return result


if __name__ == "__main__":
    quick_test()

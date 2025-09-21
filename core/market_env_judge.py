"""
Market Environment Judge - Simplified implementation
"""

import numpy as np

try:
    import joblib
    from sklearn.cluster import KMeans
except ImportError:
    KMeans = None
    joblib = None


class MarketEnvJudge:
    """Market Environment Judge - Simplified version without Transformer dependency"""

    def __init__(self, kmeans_clusters: int = 4, freq: str = "D"):
        """
        Args:
            kmeans_clusters: Number of KMeans clusters
            freq: Data frequency daily or minute15
        """
        if KMeans:
            self.kmeans = KMeans(n_clusters=kmeans_clusters, random_state=42)
        else:
            self.kmeans = None
        self.freq = freq
        self.state_map = {0: "bull", 1: "bear", 2: "sideways", 3: "volatile"}

    def predict_state(self, market_data: np.ndarray) -> dict[str, str]:
        """
        Predict market environment state (simplified version)

        Args:
            market_data: Market data with shape (n_timesteps, n_features)

        Returns:
            Dict containing state and metrics
        """
        if len(market_data) < 20:
            return {
                "state": "sideways",
                "reason": "Insufficient data, using fallback strategy",
                "freq": self.freq,
            }

        # Calculate price momentum and volatility
        price_change = (market_data[-1, 3] - market_data[0, 3]) / market_data[
            0, 3
        ]  # Close price change
        returns = np.diff(market_data[:, 3]) / market_data[:-1, 3]
        volatility = np.std(returns)

        if self.kmeans:
            # Simplified feature: use price change and volatility
            features = np.array([[price_change, volatility]])
            # 检查样本数量是否足够进行聚类
            if len(features) >= self.kmeans.n_clusters:
                cluster = self.kmeans.fit_predict(features)[0]
                state = self.state_map.get(cluster, "sideways")
            else:
                # 样本数量不足, 使用fallback逻辑
                if price_change > 0.05:
                    state = "bull"
                elif price_change < -0.05:
                    state = "bear"
                elif volatility > 0.03:
                    state = "volatile"
                else:
                    state = "sideways"
        else:
            # Fallback logic without KMeans
            if price_change > 0.05:
                state = "bull"
            elif price_change < -0.05:
                state = "bear"
            elif volatility > 0.03:
                state = "volatile"
            else:
                state = "sideways"

        return {
            "state": state,
            "price_change": str(float(price_change)),
            "volatility": str(float(volatility)),
            "freq": self.freq,
        }

    def get_fallback_strategy(self) -> str:
        """Get fallback strategy - return when model fails"""
        return "sideways"

    def save_model(self, path: str):
        """Save model with versioning"""
        if self.kmeans is None or joblib is None:
            return

        try:
            joblib.dump({"kmeans": self.kmeans, "version": "v0.1.0"}, path)
        except Exception as e:
            print(f"Error saving model: {e}")

    def load_model(self, path: str):
        """Load model"""
        if joblib is None:
            self.kmeans = None
            return

        try:
            data = joblib.load(path)
            self.kmeans = data.get("kmeans")
        except (ImportError, FileNotFoundError, Exception) as e:
            print(f"Error loading model: {e}")
            self.kmeans = None


def quick_test():
    """Quick interface validation"""
    print("Running quick test...")
    judge = MarketEnvJudge()
    # Simulate some market data (25 days, 6 features: O, H, L, C, V, T)
    market_data = np.random.rand(25, 6) * 100
    market_data[:, 3] = 100 + np.sin(np.arange(25) / 4) * 10  # Close price

    result = judge.predict_state(market_data)
    print(f"Prediction result: {result}")
    return result


if __name__ == "__main__":
    quick_test()

#!/usr/bin/env python3
"""
Test module for enhanced features in MOE strategy.

Tests advanced feature engineering and feature selection techniques
used in the MOE (Mixture of Experts) strategy implementation.
"""

import numpy as np
import pandas as pd
import pytest


class TestEnhancedFeatures:
    """Test cases for enhanced feature engineering"""

    def test_feature_normalization(self):
        """Test feature normalization techniques"""
        # Create sample feature data
        features = pd.DataFrame(
            {
                "feature1": [100, 200, 300, 400, 500],
                "feature2": [0.1, 0.2, 0.3, 0.4, 0.5],
                "feature3": [-10, -5, 0, 5, 10],
            }
        )

        # Test min-max normalization
        normalized_minmax = (features - features.min()) / (features.max() - features.min())
        assert normalized_minmax.min().min() == 0.0
        assert normalized_minmax.max().max() == 1.0

        # Test z-score normalization
        normalized_zscore = (features - features.mean()) / features.std()
        assert abs(normalized_zscore.mean().mean()) < 0.001
        assert abs(normalized_zscore.std().mean() - 1.0) < 0.001

    def test_feature_selection(self):
        """Test feature selection methods"""
        # Create sample data with correlated features
        np.random.seed(42)
        n_samples = 100

        # Generate features with different correlation patterns
        feature1 = np.random.normal(0, 1, n_samples)
        feature2 = feature1 + np.random.normal(
            0, 0.5, n_samples
        )  # Partially correlated with extra noise
        feature3 = np.random.normal(0, 1, n_samples)  # Independent
        target = feature1 * 0.2 + feature3 * 0.8 + np.random.normal(0, 0.1, n_samples)

        # Test correlation-based selection
        data = pd.DataFrame(
            {"feature1": feature1, "feature2": feature2, "feature3": feature3, "target": target}
        )

        correlation_matrix = data.corr()
        target_correlations = correlation_matrix["target"].abs()

        # Feature 1 and 3 should have higher correlation with target
        assert target_correlations["feature1"] > target_correlations["feature2"]
        assert target_correlations["feature3"] > target_correlations["feature2"]

    def test_feature_interaction(self):
        """Test feature interaction creation"""
        # Create base features
        feature1 = np.array([1, 2, 3, 4, 5])
        feature2 = np.array([10, 20, 30, 40, 50])

        # Test multiplicative interaction
        interaction_mult = feature1 * feature2
        expected_mult = np.array([10, 40, 90, 160, 250])
        np.testing.assert_array_equal(interaction_mult, expected_mult)

        # Test additive interaction
        interaction_add = feature1 + feature2
        expected_add = np.array([11, 22, 33, 44, 55])
        np.testing.assert_array_equal(interaction_add, expected_add)

        # Test ratio interaction
        interaction_ratio = feature2 / feature1
        expected_ratio = np.array([10, 10, 10, 10, 10])
        np.testing.assert_array_equal(interaction_ratio, expected_ratio)

    def test_time_series_features(self):
        """Test time-series specific feature engineering"""
        # Create time series data
        dates = pd.date_range("2023-01-01", periods=50, freq="D")
        prices = np.cumsum(np.random.normal(0, 1, 50)) + 100

        data = pd.DataFrame({"price": prices}, index=dates)

        # Test rolling window features
        rolling_mean = data["price"].rolling(window=5).mean()
        rolling_std = data["price"].rolling(window=5).std()

        assert len(rolling_mean) == len(data)
        assert len(rolling_std) == len(data)

        # Test lag features
        lag_1 = data["price"].shift(1)
        lag_5 = data["price"].shift(5)

        assert lag_1.iloc[1] == data["price"].iloc[0]
        assert lag_5.iloc[5] == data["price"].iloc[0]

        # Test momentum features
        momentum_5 = data["price"] / data["price"].shift(5) - 1
        assert momentum_5.iloc[5] == (data["price"].iloc[5] / data["price"].iloc[0] - 1)

    def test_feature_importance_ranking(self):
        """Test feature importance calculation and ranking"""
        # Create sample data with known importance
        np.random.seed(42)
        n_samples = 100

        # Important features
        important_feature1 = np.random.normal(0, 1, n_samples)
        important_feature2 = np.random.normal(0, 1, n_samples)

        # Noise features
        noise_feature1 = np.random.normal(0, 1, n_samples)
        noise_feature2 = np.random.normal(0, 1, n_samples)

        # Target with known relationship
        target = (
            important_feature1 * 0.7
            + important_feature2 * 0.3
            + np.random.normal(0, 0.1, n_samples)
        )

        data = pd.DataFrame(
            {
                "important1": important_feature1,
                "important2": important_feature2,
                "noise1": noise_feature1,
                "noise2": noise_feature2,
                "target": target,
            }
        )

        # Calculate feature importance using correlation
        correlations = data.corr()["target"].abs()

        # Important features should have higher correlation
        assert correlations["important1"] > correlations["noise1"]
        assert correlations["important2"] > correlations["noise2"]

        # Rank features by importance
        ranked_features = correlations.sort_values(ascending=False)

        # Important features should be at the top
        top_features = ranked_features.index[:2]
        assert "important1" in top_features or "important2" in top_features


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

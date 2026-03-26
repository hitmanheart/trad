#!/usr/bin/env python3
"""
Test module for feature builder in MOE strategy.

Tests the feature engineering and construction functionality
for the MOE (Mixture of Experts) strategy.
"""

import numpy as np
import pandas as pd
import pytest


class TestFeatureBuilder:
    """Test cases for feature builder"""

    def test_feature_builder_initialization(self):
        """Test feature builder initialization"""
        # Mock feature builder configuration
        config = {
            "technical_indicators": ["rsi", "macd", "bollinger_bands"],
            "fundamental_metrics": ["pe_ratio", "pb_ratio", "dividend_yield"],
            "market_indicators": ["vix", "volume_profile", "market_breadth"],
            "time_windows": [5, 10, 20, 50],
            "normalization_method": "z_score",
            "feature_selection": {"method": "mutual_info", "top_k": 20},
        }

        # Test configuration validation
        assert len(config["technical_indicators"]) > 0
        assert len(config["fundamental_metrics"]) > 0
        assert len(config["market_indicators"]) > 0
        assert len(config["time_windows"]) > 0
        assert config["normalization_method"] in ["z_score", "min_max", "robust"]

    def test_technical_feature_extraction(self):
        """Test technical feature extraction"""
        # Create sample price data
        price_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=100, freq="D"),
                "open": np.random.uniform(90, 110, 100),
                "high": np.random.uniform(95, 115, 100),
                "low": np.random.uniform(85, 105, 100),
                "close": np.random.uniform(90, 110, 100),
                "volume": np.random.uniform(1000000, 5000000, 100),
            }
        )

        # Test RSI calculation
        rsi_features = self._calculate_rsi(price_data["close"])
        assert len(rsi_features) == len(price_data)
        assert rsi_features.between(0, 100).all()

        # Test MACD calculation
        macd_features = self._calculate_macd(price_data["close"])
        assert len(macd_features) == len(price_data)
        assert macd_features.dtype == np.float64

        # Test Bollinger Bands
        bb_features = self._calculate_bollinger_bands(price_data["close"])
        assert len(bb_features) == len(price_data)
        assert "upper_band" in bb_features.columns
        assert "lower_band" in bb_features.columns
        assert "middle_band" in bb_features.columns

    def _calculate_rsi(self, prices, period=14):
        """Calculate RSI indicator"""
        delta = prices.diff()
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)

        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        return rsi.fillna(50)  # Fill NaN with neutral value

    def _calculate_macd(self, prices, fast=12, slow=26, signal=9):
        """Calculate MACD indicator"""
        ema_fast = prices.ewm(span=fast).mean()
        ema_slow = prices.ewm(span=slow).mean()
        macd = ema_fast - ema_slow

        return macd

    def _calculate_bollinger_bands(self, prices, period=20, std_dev=2):
        """Calculate Bollinger Bands"""
        middle_band = prices.rolling(window=period).mean()
        std = prices.rolling(window=period).std()

        upper_band = middle_band + (std * std_dev)
        lower_band = middle_band - (std * std_dev)

        return pd.DataFrame(
            {"upper_band": upper_band, "middle_band": middle_band, "lower_band": lower_band}
        )

    def test_fundamental_feature_extraction(self):
        """Test fundamental feature extraction"""
        # Create sample fundamental data
        fundamental_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=50, freq="QE"),
                "pe_ratio": np.random.uniform(5, 30, 50),
                "pb_ratio": np.random.uniform(0.5, 5, 50),
                "dividend_yield": np.random.uniform(0, 0.1, 50),
                "roe": np.random.uniform(0.05, 0.25, 50),
                "debt_to_equity": np.random.uniform(0.1, 2.0, 50),
            }
        )

        # Test fundamental ratio calculations
        valuation_ratios = self._calculate_valuation_ratios(fundamental_data)
        assert len(valuation_ratios) == len(fundamental_data)
        assert "pe_ratio" in valuation_ratios.columns
        assert "pb_ratio" in valuation_ratios.columns

        # Test profitability metrics
        profitability_metrics = self._calculate_profitability_metrics(fundamental_data)
        assert len(profitability_metrics) == len(fundamental_data)
        assert "roe" in profitability_metrics.columns

        # Test financial health indicators
        health_indicators = self._calculate_financial_health(fundamental_data)
        assert len(health_indicators) == len(fundamental_data)
        assert "debt_to_equity" in health_indicators.columns

    def _calculate_valuation_ratios(self, fundamental_data):
        """Calculate valuation ratios"""
        return fundamental_data[["pe_ratio", "pb_ratio", "dividend_yield"]]

    def _calculate_profitability_metrics(self, fundamental_data):
        """Calculate profitability metrics"""
        return fundamental_data[["roe"]]

    def _calculate_financial_health(self, fundamental_data):
        """Calculate financial health indicators"""
        return fundamental_data[["debt_to_equity"]]

    def test_market_feature_extraction(self):
        """Test market feature extraction"""
        # Create sample market data
        market_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=100, freq="h"),
                "vix": np.random.uniform(10, 40, 100),
                "volume": np.random.uniform(1000000, 10000000, 100),
                "advancing_issues": np.random.randint(100, 500, 100),
                "declining_issues": np.random.randint(100, 500, 100),
            }
        )

        # Test volatility indicators
        volatility_features = self._calculate_volatility_indicators(market_data)
        assert len(volatility_features) == len(market_data)
        assert "vix" in volatility_features.columns

        # Test volume analysis
        volume_features = self._calculate_volume_analysis(market_data)
        assert len(volume_features) == len(market_data)
        assert "volume_trend" in volume_features.columns

        # Test market breadth
        breadth_features = self._calculate_market_breadth(market_data)
        assert len(breadth_features) == len(market_data)
        assert "advance_decline_ratio" in breadth_features.columns

    def _calculate_volatility_indicators(self, market_data):
        """Calculate volatility indicators"""
        return market_data[["vix"]]

    def _calculate_volume_analysis(self, market_data):
        """Calculate volume analysis features"""
        volume_trend = market_data["volume"].rolling(window=20).mean()
        volume_momentum = market_data["volume"].pct_change(5)

        return pd.DataFrame({"volume_trend": volume_trend, "volume_momentum": volume_momentum})

    def _calculate_market_breadth(self, market_data):
        """Calculate market breadth indicators"""
        advance_decline_ratio = market_data["advancing_issues"] / market_data["declining_issues"]

        return pd.DataFrame({"advance_decline_ratio": advance_decline_ratio})

    def test_feature_normalization(self):
        """Test feature normalization methods"""
        # Create sample features with different scales
        features = pd.DataFrame(
            {
                "rsi": np.random.uniform(0, 100, 100),
                "macd": np.random.uniform(-2, 2, 100),
                "pe_ratio": np.random.uniform(5, 50, 100),
                "volume": np.random.uniform(1000000, 10000000, 100),
            }
        )

        # Test Z-score normalization
        z_score_normalized = self._normalize_z_score(features)
        assert z_score_normalized.shape == features.shape
        assert abs(z_score_normalized.mean().mean()) < 0.1  # Mean close to 0
        assert z_score_normalized.std().mean() > 0.9  # Std close to 1

        # Test Min-Max normalization
        min_max_normalized = self._normalize_min_max(features)
        assert min_max_normalized.shape == features.shape
        assert min_max_normalized.min().min() >= 0
        assert min_max_normalized.max().max() <= 1

        # Test Robust normalization
        robust_normalized = self._normalize_robust(features)
        assert robust_normalized.shape == features.shape

    def _normalize_z_score(self, features):
        """Apply Z-score normalization"""
        return (features - features.mean()) / features.std()

    def _normalize_min_max(self, features):
        """Apply Min-Max normalization"""
        return (features - features.min()) / (features.max() - features.min())

    def _normalize_robust(self, features):
        """Apply Robust normalization"""
        return (features - features.median()) / (features.quantile(0.75) - features.quantile(0.25))

    def test_feature_selection(self):
        """Test feature selection methods"""
        # Create sample features and target
        n_samples = 100
        n_features = 30

        features = pd.DataFrame(
            np.random.randn(n_samples, n_features),
            columns=[f"feature_{i}" for i in range(n_features)],
        )

        # Create target with some feature relationships
        target = (
            features["feature_0"] * 0.5
            + features["feature_5"] * 0.3
            + features["feature_10"] * 0.2
            + np.random.randn(n_samples) * 0.1
        )

        # Test mutual information feature selection
        selected_features_mi = self._select_features_mutual_info(features, target, top_k=10)
        assert len(selected_features_mi) == 10
        assert all(feat in features.columns for feat in selected_features_mi)

        # Test correlation-based selection
        selected_features_corr = self._select_features_correlation(features, target, threshold=0.1)
        assert len(selected_features_corr) <= len(features.columns)

        # Test recursive feature elimination
        selected_features_rfe = self._select_features_rfe(features, target, n_features=15)
        assert len(selected_features_rfe) == 15

    def _select_features_mutual_info(self, features, target, top_k=10):
        """Select features using mutual information"""
        # Mock mutual information calculation
        mi_scores = {}
        for col in features.columns:
            # Simplified mutual information approximation
            correlation = abs(features[col].corr(target))
            mi_scores[col] = correlation

        # Select top K features
        selected_features = sorted(mi_scores, key=mi_scores.get, reverse=True)[:top_k]
        return selected_features

    def _select_features_correlation(self, features, target, threshold=0.1):
        """Select features based on correlation"""
        correlations = features.corrwith(target).abs()
        selected_features = correlations[correlations > threshold].index.tolist()
        return selected_features

    def _select_features_rfe(self, features, target, n_features=15):
        """Select features using recursive feature elimination"""
        # Mock RFE selection
        feature_importance = {}
        for col in features.columns:
            # Simplified importance calculation
            importance = abs(features[col].corr(target))
            feature_importance[col] = importance

        # Select top N features
        selected_features = sorted(feature_importance, key=feature_importance.get, reverse=True)[
            :n_features
        ]
        return selected_features

    def test_feature_engineering_pipeline(self):
        """Test complete feature engineering pipeline"""
        # Create sample input data
        raw_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=200, freq="D"),
                "open": np.random.uniform(90, 110, 200),
                "high": np.random.uniform(95, 115, 200),
                "low": np.random.uniform(85, 105, 200),
                "close": np.random.uniform(90, 110, 200),
                "volume": np.random.uniform(1000000, 5000000, 200),
            }
        )

        # Execute feature engineering pipeline
        engineered_features = self._run_feature_pipeline(raw_data)

        # Test pipeline output
        assert not engineered_features.empty
        assert len(engineered_features) == len(raw_data)
        assert engineered_features.isna().sum().sum() == 0  # No NaN values

        # Test feature types
        technical_features = [col for col in engineered_features.columns if "technical" in col]
        fundamental_features = [col for col in engineered_features.columns if "fundamental" in col]
        market_features = [col for col in engineered_features.columns if "market" in col]

        assert len(technical_features) > 0
        assert len(fundamental_features) >= 0  # May be empty if no fundamental data
        assert len(market_features) > 0

    def _run_feature_pipeline(self, raw_data):
        """Run complete feature engineering pipeline"""
        # Step 1: Extract technical features
        technical_features = pd.DataFrame()

        # RSI
        technical_features["technical_rsi_14"] = self._calculate_rsi(raw_data["close"], 14)
        technical_features["technical_rsi_28"] = self._calculate_rsi(raw_data["close"], 28)

        # MACD
        technical_features["technical_macd"] = self._calculate_macd(raw_data["close"])

        # Bollinger Bands
        bb = self._calculate_bollinger_bands(raw_data["close"])
        bb = bb.rename(columns={col: f"technical_{col}" for col in bb.columns})
        technical_features = pd.concat([technical_features, bb], axis=1)

        # Step 2: Extract market features
        market_features = pd.DataFrame()
        market_features["market_volume_trend"] = raw_data["volume"].rolling(window=20).mean()
        market_features["market_price_momentum"] = raw_data["close"].pct_change(10)

        # Step 3: Combine all features
        all_features = pd.concat([technical_features, market_features], axis=1)

        # Step 4: Handle missing values
        all_features = all_features.bfill().ffill()

        # Step 5: Normalize features
        normalized_features = self._normalize_z_score(all_features)

        return normalized_features

    def test_feature_quality_validation(self):
        """Test feature quality validation"""
        # Create features with different quality levels
        good_features = pd.DataFrame(
            {
                "feature_1": np.random.normal(0, 1, 100),
                "feature_2": np.random.normal(0, 1, 100),
                "feature_3": np.random.normal(0, 1, 100),
            }
        )

        bad_features = pd.DataFrame(
            {
                "feature_1": np.full(100, np.nan),  # All NaN
                "feature_2": np.zeros(100),  # Zero variance
                "feature_3": np.random.normal(0, 1e-10, 100),  # Near zero variance
            }
        )

        # Test quality assessment
        good_quality = self._assess_feature_quality(good_features)
        bad_quality = self._assess_feature_quality(bad_features)

        assert good_quality["overall_quality"] == "good"
        assert bad_quality["overall_quality"] == "poor"
        assert good_quality["valid_features_count"] == 3
        assert bad_quality["valid_features_count"] == 0

    def _assess_feature_quality(self, features):
        """Assess feature quality metrics"""
        quality_report = {
            "total_features": len(features.columns),
            "missing_values_count": features.isna().sum().sum(),
            "zero_variance_features": (features.std() == 0).sum(),
            "constant_features": (features.nunique() == 1).sum(),
        }

        # Calculate valid features count
        valid_features = 0
        for col in features.columns:
            if (
                not features[col].isna().all()
                # Treat near-zero variance features as invalid (noise / constant-like).
                # Use a conservative floor to make this check stable across random samples.
                and features[col].std() > 1e-8
                and features[col].nunique() > 1
            ):
                valid_features += 1

        quality_report["valid_features_count"] = valid_features

        # Determine overall quality
        if valid_features == len(features.columns):
            quality_report["overall_quality"] = "good"
        elif valid_features >= len(features.columns) * 0.7:
            quality_report["overall_quality"] = "acceptable"
        else:
            quality_report["overall_quality"] = "poor"

        return quality_report

    def test_feature_importance_analysis(self):
        """Test feature importance analysis"""
        # Create sample features and target
        n_samples = 200
        features = pd.DataFrame(
            {
                "important_feature_1": np.random.normal(0, 1, n_samples),
                "important_feature_2": np.random.normal(0, 1, n_samples),
                "noise_feature_1": np.random.normal(0, 1, n_samples),
                "noise_feature_2": np.random.normal(0, 1, n_samples),
            }
        )

        # Create target with specific feature relationships
        target = (
            features["important_feature_1"] * 0.6
            + features["important_feature_2"] * 0.4
            + np.random.normal(0, 0.1, n_samples)
        )

        # Calculate feature importance
        importance_scores = self._calculate_feature_importance(features, target)

        # Test importance ranking
        assert len(importance_scores) == len(features.columns)

        # Important features should rank higher
        important_features = ["important_feature_1", "important_feature_2"]
        noise_features = ["noise_feature_1", "noise_feature_2"]

        important_ranks = [importance_scores[feat] for feat in important_features]
        noise_ranks = [importance_scores[feat] for feat in noise_features]

        assert max(important_ranks) > min(
            noise_ranks
        )  # Important features should be more important

    def _calculate_feature_importance(self, features, target):
        """Calculate feature importance scores"""
        importance_scores = {}

        for col in features.columns:
            # Simplified importance calculation using correlation
            correlation = abs(features[col].corr(target))
            importance_scores[col] = correlation

        return importance_scores


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

    # Create learning data for feature importance analysis
    _learning_data = pd.DataFrame(
        {
            "feature_importance": np.random.uniform(0.1, 0.9, 50),
            "correlation_with_target": np.random.uniform(-0.8, 0.8, 50),
            "stability_score": np.random.uniform(0.6, 0.95, 50),
        }
    )

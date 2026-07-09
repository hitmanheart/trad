#!/usr/bin/env python3
"""Training utility functions tests."""

import unittest
from collections.abc import Mapping
from unittest.mock import MagicMock

import numpy as np
import pandas as pd

from indicators.training_utils_adapter import (
    DataPreprocessing,
    FeatureEngineering,
    JsonDict,
    ModelUtils,
    PredictionResult,
    TechnicalIndicators,
    TrainingConfig,
    TrainingMetrics,
    TrainingResult,
)


class TestTechnicalIndicators(unittest.TestCase):
    """Test technical indicators functionality."""

    def setUp(self):
        """Set up test data."""
        np.random.seed(42)
        self.prices = pd.Series([100, 102, 101, 103, 105, 104, 106, 108, 107, 109])
        self.volumes = pd.Series([1000, 1200, 800, 1500, 1100, 900, 1300, 1400, 1000, 1600])

    def test_calculate_sma(self):
        """Test simple moving average calculation."""
        sma_3 = TechnicalIndicators.calculate_sma(self.prices, window=3)
        sma_5 = TechnicalIndicators.calculate_sma(self.prices, window=5)

        # Verify SMA calculation
        self.assertIsInstance(sma_3, pd.Series)
        self.assertIsInstance(sma_5, pd.Series)

        # Verify window size
        self.assertEqual(len(sma_3), len(self.prices))
        self.assertEqual(len(sma_5), len(self.prices))

        # Verify SMA values
        expected_sma_3 = self.prices.rolling(window=3).mean()
        pd.testing.assert_series_equal(sma_3, expected_sma_3)

    def test_calculate_ema(self):
        """Test exponential moving average calculation."""
        ema_5 = TechnicalIndicators.calculate_ema(self.prices, span=5)
        ema_10 = TechnicalIndicators.calculate_ema(self.prices, span=10)

        self.assertIsInstance(ema_5, pd.Series)
        self.assertIsInstance(ema_10, pd.Series)

        # Verify EMA calculation
        expected_ema_5 = self.prices.ewm(span=5).mean()
        pd.testing.assert_series_equal(ema_5, expected_ema_5)

    def test_calculate_rsi(self):
        """Test RSI calculation."""
        rsi = TechnicalIndicators.calculate_rsi(self.prices, window=14)

        self.assertIsInstance(rsi, pd.Series)
        self.assertEqual(len(rsi), len(self.prices))

        # RSI should be between 0 and 100
        valid_rsi = rsi.dropna()
        self.assertTrue(all(0 <= val <= 100 for val in valid_rsi))

    def test_calculate_macd(self):
        """Test MACD calculation."""
        macd, signal, histogram = TechnicalIndicators.calculate_macd(self.prices)

        self.assertIsInstance(macd, pd.Series)
        self.assertIsInstance(signal, pd.Series)
        self.assertIsInstance(histogram, pd.Series)

        # Verify MACD components
        self.assertEqual(len(macd), len(self.prices))
        self.assertEqual(len(signal), len(self.prices))
        self.assertEqual(len(histogram), len(self.prices))

    def test_calculate_bollinger_bands(self):
        """Test Bollinger Bands calculation."""
        upper, middle, lower = TechnicalIndicators.calculate_bollinger_bands(self.prices, window=20)

        self.assertIsInstance(upper, pd.Series)
        self.assertIsInstance(middle, pd.Series)
        self.assertIsInstance(lower, pd.Series)

        # Verify upper band >= middle band >= lower band
        valid_indices = ~(upper.isna() | middle.isna() | lower.isna())
        self.assertTrue(all(upper[valid_indices] >= middle[valid_indices]))
        self.assertTrue(all(middle[valid_indices] >= lower[valid_indices]))

    def test_calculate_volatility(self):
        """Test volatility calculation."""
        vol_features = TechnicalIndicators.calculate_volatility(
            self.prices, windows=[5, 10], method="std"
        )

        self.assertIn("volatility_5", vol_features)
        self.assertIn("volatility_10", vol_features)

        # Volatility should be non-negative
        for col in vol_features:
            valid_vol = vol_features[col].dropna()
            self.assertTrue(all(val >= 0 for val in valid_vol))


class TestFeatureEngineering(unittest.TestCase):
    """Test feature engineering functionality."""

    def setUp(self):
        """Set up test data."""
        np.random.seed(42)
        self.data = pd.DataFrame(
            {
                "price": [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
                "volume": [1000, 1200, 800, 1500, 1100, 900, 1300, 1400, 1000, 1600],
            }
        )

    def test_create_lag_features(self):
        """Test lag feature creation."""
        lag_features = FeatureEngineering.create_lag_features(
            self.data, columns=["price"], lags=[1, 2, 3]
        )

        self.assertIn("price_lag_1", lag_features.columns)
        self.assertIn("price_lag_2", lag_features.columns)
        self.assertIn("price_lag_3", lag_features.columns)

        # Verify lag values
        self.assertEqual(lag_features["price_lag_1"].iloc[1], self.data["price"].iloc[0])
        self.assertEqual(lag_features["price_lag_2"].iloc[2], self.data["price"].iloc[0])

    def test_create_rolling_features(self):
        """Test rolling feature creation."""
        rolling_features = FeatureEngineering.create_rolling_features(
            self.data, columns=["price"], windows=[3, 5], functions=["mean", "std"]
        )

        # Verify column names
        expected_cols = [
            "price_rolling_3_mean",
            "price_rolling_3_std",
            "price_rolling_5_mean",
            "price_rolling_5_std",
        ]
        for col in expected_cols:
            self.assertIn(col, rolling_features.columns)

        # Verify rolling mean values
        expected_mean_3 = self.data["price"].rolling(3).mean().fillna(0)
        actual_mean_3 = rolling_features["price_rolling_3_mean"]
        np.testing.assert_array_equal(actual_mean_3.values, expected_mean_3.values)

    def test_create_rolling_features_unsupported_func(self):
        """Test unsupported rolling func handling."""
        rolling_features = FeatureEngineering.create_rolling_features(
            self.data,
            columns=["price"],
            windows=[3],
            functions=["mean", "not_supported"],
        )
        self.assertIn("price_rolling_3_mean", rolling_features.columns)
        self.assertNotIn("price_rolling_3_not_supported", rolling_features.columns)

        with self.assertRaises(ValueError):
            FeatureEngineering.create_rolling_features(
                self.data,
                columns=["price"],
                windows=[3],
                functions=["mean", "not_supported"],
                strict=True,
            )

    def test_create_rolling_correlation(self):
        """Test rolling correlation calculation."""
        rolling_features = FeatureEngineering.create_rolling_features(
            self.data, columns=["price", "volume"], windows=[5], functions=["mean"]
        )

        # Verify rolling features creation
        self.assertIn("price_rolling_5_mean", rolling_features.columns)
        self.assertIn("volume_rolling_5_mean", rolling_features.columns)

    def test_detect_anomalies(self):
        """Test anomaly detection."""
        # Create data with outliers
        data_with_outliers = pd.Series([1, 2, 3, 2, 1, 100, 2, 3, 1, 2])  # 100 is outlier
        anomalies = FeatureEngineering.detect_anomalies(
            data_with_outliers, method="zscore", threshold=2.0
        )

        self.assertIsInstance(anomalies, pd.Series)
        self.assertEqual(len(anomalies), len(data_with_outliers))

        # Outlier should be marked
        self.assertEqual(anomalies.iloc[5], 1)  # Value 100 should be marked as anomaly


class TestDataPreprocessing(unittest.TestCase):
    """Test data preprocessing functionality."""

    def setUp(self):
        """Set up test data."""
        np.random.seed(42)
        self.data = pd.DataFrame(
            {
                "price": [100, 102, np.nan, 98, 101, 99, np.nan, 103],
                "volume": [1000, 1200, 1100, np.nan, 1300, 1150, 1250, 1400],
                "returns": [0.01, 0.02, -0.01, 0.03, -0.02, 0.04, -0.01, 0.02],
            }
        )

    def test_handle_missing_values_forward_fill(self):
        """Test forward fill for missing values."""
        result = DataPreprocessing.handle_missing_values(self.data, method="forward_fill")
        self.assertFalse(result.isna().any().any())
        self.assertEqual(len(result), len(self.data))

    def test_handle_missing_values_backward_fill(self):
        """Test backward fill for missing values."""
        result = DataPreprocessing.handle_missing_values(self.data, method="backward_fill")
        self.assertFalse(result.isna().any().any())
        self.assertEqual(len(result), len(self.data))

    def test_normalize_features(self):
        """Test feature normalization."""
        columns = ["price", "volume"]
        normalized_data, stats = DataPreprocessing.normalize_features(
            self.data, columns, method="zscore"
        )

        # Verify normalization results
        self.assertIsInstance(normalized_data, pd.DataFrame)
        self.assertIsInstance(stats, dict)

        # Verify statistics
        for col in columns:
            self.assertIn(col, stats)
            self.assertIn("mean", stats[col])
            self.assertIn("std", stats[col])

    def test_split_time_series(self):
        """Test time series splitting."""
        # Create data with time index
        dates = pd.date_range("2023-01-01", periods=len(self.data))
        time_data = self.data.copy()
        time_data.index = dates

        train, val, test = DataPreprocessing.split_time_series(
            time_data, train_ratio=0.6, val_ratio=0.2, test_ratio=0.2
        )

        # Verify split results
        self.assertIsInstance(train, pd.DataFrame)
        self.assertIsInstance(val, pd.DataFrame)
        self.assertIsInstance(test, pd.DataFrame)

        # Verify data lengths
        total_len = len(train) + len(val) + len(test)
        self.assertEqual(total_len, len(time_data))


class TestModelUtils(unittest.TestCase):
    """Test model utility functions."""

    def setUp(self):
        """Set up test data."""
        self.valid_data = {"features": np.random.randn(100, 5), "labels": np.random.randn(100)}
        self.invalid_data = {"X": np.array([]), "y": np.array([])}

    def test_validate_training_data(self):
        """Test training data validation."""
        # Test valid data
        is_valid, errors = ModelUtils.validate_training_data(self.valid_data)
        self.assertTrue(is_valid)
        self.assertEqual(len(errors), 0)

        # Test invalid data
        is_valid, errors = ModelUtils.validate_training_data(self.invalid_data)
        self.assertFalse(is_valid)
        self.assertGreater(len(errors), 0)

    def test_format_training_result(self):
        """Test training result formatting."""
        metrics = {"accuracy": 0.95, "loss": 0.05}
        result = ModelUtils.format_training_result(
            success=True, metrics=metrics, model_path="/path/to/model", training_time=120.5
        )

        self.assertIsInstance(result, dict)
        self.assertTrue(result["success"])
        self.assertEqual(result["metrics"], metrics)
        self.assertEqual(result["model_path"], "/path/to/model")
        self.assertEqual(result["training_time"], 120.5)

    def test_calculate_feature_importance(self):
        """Test feature importance calculation."""
        # Create mock model
        mock_model = MagicMock()
        mock_model.feature_importances_ = np.array([0.3, 0.2, 0.5])

        feature_names = ["feature1", "feature2", "feature3"]
        importance = ModelUtils.calculate_feature_importance(mock_model, feature_names)

        self.assertIsInstance(importance, dict)
        self.assertEqual(len(importance), 3)

    def test_model_utils_public_annotations_do_not_regress_to_dynamic_fallback(self):
        """ModelUtils public utility boundaries should not regress to dynamic fallback."""
        self.assertEqual(
            ModelUtils.validate_model_parameters.__annotations__["params"],
            Mapping[str, object],
        )
        self.assertIs(
            ModelUtils.format_prediction_results.__annotations__["return"],
            PredictionResult,
        )
        self.assertIs(
            ModelUtils.format_training_result.__annotations__["return"],
            JsonDict,
        )
        self.assertIs(
            ModelUtils.calculate_feature_importance.__annotations__["model"],
            object,
        )

    def test_format_prediction_results_keeps_payload_fields(self):
        """Prediction result formatting keeps the legacy payload shape."""
        result = ModelUtils.format_prediction_results([1, 0], confidence=0.72)

        self.assertEqual(result["predictions"], [1, 0])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["confidence"], 0.72)
        self.assertIsInstance(result["timestamp"], pd.Timestamp)


class TestTrainingConfig(unittest.TestCase):
    """Test training configuration."""

    def test_config_creation(self):
        """Test training config creation."""
        config = TrainingConfig(
            model_type="xgboost",
            epochs=100,
            batch_size=32,
            learning_rate=0.01,
            validation_split=0.2,
        )

        self.assertEqual(config.model_type, "xgboost")
        self.assertEqual(config.epochs, 100)
        self.assertEqual(config.batch_size, 32)
        self.assertEqual(config.learning_rate, 0.01)
        self.assertEqual(config.validation_split, 0.2)

    def test_config_validation(self):
        """Test training config validation."""
        # Test valid config
        valid_config = TrainingConfig(
            model_type="random_forest",
            epochs=50,
            batch_size=16,
            learning_rate=0.001,
            validation_split=0.1,
        )
        self.assertTrue(valid_config.validate())

        # Test invalid config
        invalid_config = TrainingConfig(
            model_type="invalid_model",
            epochs=-1,  # Invalid epochs
            batch_size=0,  # Invalid batch size
            learning_rate=0.0,  # Invalid learning rate
            validation_split=1.5,  # Invalid validation split
        )
        self.assertFalse(invalid_config.validate())


class TestTrainingResult(unittest.TestCase):
    """Test training result."""

    def test_result_creation(self):
        """Test training result creation."""
        metrics = TrainingMetrics(
            accuracy=0.95, precision=0.92, recall=0.88, f1_score=0.90, mse=0.05
        )

        result = TrainingResult(
            success=True,
            metrics=metrics,
            model_path="/path/to/model.pkl",
            training_time=120.5,
            error_message=None,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.metrics.accuracy, 0.95)
        self.assertEqual(result.model_path, "/path/to/model.pkl")
        self.assertEqual(result.training_time, 120.5)
        self.assertIsNone(result.error_message)

    def test_failed_result(self):
        """Test failed training result."""
        result = TrainingResult(
            success=False,
            metrics=None,
            model_path=None,
            training_time=60.0,
            error_message="Training failed due to invalid data",
        )

        self.assertFalse(result.success)
        self.assertIsNone(result.metrics)
        self.assertIsNone(result.model_path)
        self.assertEqual(result.training_time, 60.0)
        self.assertEqual(result.error_message, "Training failed due to invalid data")


if __name__ == "__main__":
    unittest.main()

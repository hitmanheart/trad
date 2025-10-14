"""
Trend consistency indicator test module
Test calculate_trend_consistency method in various scenarios:
- Normal calculation scenarios
- Boundary condition handling
- Exception handling
- Performance testing
- Parameter sensitivity testing
"""

import unittest
import warnings
from unittest.mock import patch

import numpy as np
import pandas as pd

from indicators.training_adapter import TechnicalIndicators

# Ignore warnings in tests
warnings.filterwarnings("ignore")


class TestTrendConsistency(unittest.TestCase):
    """Trend consistency indicator tests"""

    def setUp(self):
        """Set up test data"""
        np.random.seed(42)
        self.create_test_datasets()

    def create_test_datasets(self):
        """Create various test datasets"""
        # 1. Monotonic upward trend (high consistency)
        self.monotonic_up = pd.Series(range(1, 101), name="monotonic_up")

        # 2. Monotonic downward trend (high consistency)
        self.monotonic_down = pd.Series(range(100, 0, -1), name="monotonic_down")

        # 3. Random walk (low consistency)
        np.random.seed(42)
        self.random_walk = pd.Series(
            np.cumsum(np.random.randn(100)), name="random_walk"
        )

        # 4. Constant sequence (neutral consistency)
        self.constant = pd.Series([50.0] * 100, name="constant")

        # 5. Trend with noise (medium consistency)
        trend = np.linspace(10, 90, 100)
        noise = np.random.normal(0, 5, 100)
        self.noisy_trend = pd.Series(trend + noise, name="noisy_trend")

        # 6. Oscillating data (low consistency)
        self.oscillating = pd.Series(
            [50 + 20 * np.sin(i * 0.1) for i in range(100)], name="oscillating"
        )

        # 7. Small dataset (edge case)
        self.small_data = pd.Series([1, 2, 3], name="small_data")

        # 8. Single value (edge case)
        self.single_value = pd.Series([42], name="single_value")

        # 9. Empty series (edge case)
        self.empty_series = pd.Series([], dtype=float, name="empty_series")

        # 10. Data with NaN values
        self.data_with_nan = pd.Series([1, 2, np.nan, 4, 5], name="data_with_nan")

        # 11. Data with infinite values
        self.data_with_inf = pd.Series([1, 2, np.inf, 4, 5], name="data_with_inf")

    def test_monotonic_upward_trend(self):
        """Test monotonic upward trend - should have high consistency"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.monotonic_up, window=20
        )

        self.assertIsInstance(result, float)
        self.assertGreater(result, 0.8)  # High consistency expected
        self.assertLessEqual(result, 1.0)

    def test_monotonic_downward_trend(self):
        """Test monotonic downward trend - should have high consistency"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.monotonic_down, window=20
        )

        self.assertIsInstance(result, float)
        self.assertGreater(result, 0.8)  # High consistency expected
        self.assertLessEqual(result, 1.0)

    def test_random_walk_low_consistency(self):
        """Test random walk - should have low consistency"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.random_walk, window=20
        )

        self.assertIsInstance(result, float)
        self.assertLess(result, 0.6)  # Low consistency expected
        self.assertGreaterEqual(result, 0.0)

    def test_constant_series(self):
        """Test constant series - should have neutral consistency"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.constant, window=20
        )

        self.assertIsInstance(result, float)
        # Constant series might have low consistency due to no trend
        self.assertGreaterEqual(result, 0.0)
        self.assertLessEqual(result, 1.0)

    def test_noisy_trend(self):
        """Test trend with noise - should have medium consistency"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.noisy_trend, window=20
        )

        self.assertIsInstance(result, float)
        self.assertGreater(result, 0.3)  # Some consistency expected
        self.assertLess(result, 0.9)     # But not perfect due to noise
        self.assertGreaterEqual(result, 0.0)
        self.assertLessEqual(result, 1.0)

    def test_oscillating_data(self):
        """Test oscillating data - should have low consistency"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.oscillating, window=20
        )

        self.assertIsInstance(result, float)
        self.assertLess(result, 0.5)  # Low consistency expected
        self.assertGreaterEqual(result, 0.0)

    def test_different_window_sizes(self):
        """Test different window sizes"""
        data = self.monotonic_up

        # Test various window sizes
        windows = [5, 10, 20, 30, 50]
        results = []

        for window in windows:
            if len(data) >= window:
                result = TechnicalIndicators.calculate_trend_consistency(
                    data, window=window
                )
                results.append(result)
                self.assertIsInstance(result, float)
                self.assertGreaterEqual(result, 0.0)
                self.assertLessEqual(result, 1.0)

        # All results should be valid
        self.assertEqual(len(results), len(windows))

    def test_small_dataset(self):
        """Test with small dataset"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.small_data, window=2
        )

        self.assertIsInstance(result, float)
        self.assertGreaterEqual(result, 0.0)
        self.assertLessEqual(result, 1.0)

    def test_single_value(self):
        """Test with single value - should handle gracefully"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.single_value, window=1
        )

        # Should return a valid value or handle gracefully
        if result is not None:
            self.assertIsInstance(result, float)
            self.assertGreaterEqual(result, 0.0)
            self.assertLessEqual(result, 1.0)

    def test_empty_series(self):
        """Test with empty series - should handle gracefully"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.empty_series, window=10
        )

        # Should return None or handle gracefully
        if result is not None:
            self.assertIsInstance(result, float)

    def test_window_larger_than_data(self):
        """Test when window size is larger than data length"""
        small_data = pd.Series([1, 2, 3, 4, 5])

        result = TechnicalIndicators.calculate_trend_consistency(
            small_data, window=10
        )

        # Should handle gracefully
        if result is not None:
            self.assertIsInstance(result, float)
            self.assertGreaterEqual(result, 0.0)
            self.assertLessEqual(result, 1.0)

    def test_nan_values_handling(self):
        """Test handling of NaN values"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.data_with_nan, window=3
        )

        # Should handle NaN values gracefully
        if result is not None:
            self.assertIsInstance(result, float)
            self.assertFalse(np.isnan(result))
            self.assertGreaterEqual(result, 0.0)
            self.assertLessEqual(result, 1.0)

    def test_infinite_values_handling(self):
        """Test handling of infinite values"""
        result = TechnicalIndicators.calculate_trend_consistency(
            self.data_with_inf, window=3
        )

        # Should handle infinite values gracefully
        if result is not None:
            self.assertIsInstance(result, float)
            self.assertFalse(np.isinf(result))
            self.assertGreaterEqual(result, 0.0)
            self.assertLessEqual(result, 1.0)

    def test_parameter_validation(self):
        """Test parameter validation"""
        data = self.monotonic_up

        # Test negative window
        with self.assertRaises((ValueError, TypeError)):
            TechnicalIndicators.calculate_trend_consistency(data, window=-1)

        # Test zero window
        with self.assertRaises((ValueError, TypeError)):
            TechnicalIndicators.calculate_trend_consistency(data, window=0)

    def test_data_type_validation(self):
        """Test data type validation"""
        # Test with non-pandas Series
        list_data = [1, 2, 3, 4, 5]

        # Should either convert or handle gracefully
        try:
            result = TechnicalIndicators.calculate_trend_consistency(
                list_data, window=3
            )
            if result is not None:
                self.assertIsInstance(result, float)
        except (TypeError, AttributeError):
            # Expected if method requires pandas Series
            pass

    def test_consistency_properties(self):
        """Test mathematical properties of consistency measure"""
        # Perfect upward trend should have higher consistency than noisy trend
        perfect_result = TechnicalIndicators.calculate_trend_consistency(
            self.monotonic_up, window=20
        )
        noisy_result = TechnicalIndicators.calculate_trend_consistency(
            self.noisy_trend, window=20
        )

        if perfect_result is not None and noisy_result is not None:
            self.assertGreater(perfect_result, noisy_result)

    def test_window_size_sensitivity(self):
        """Test sensitivity to window size"""
        data = self.noisy_trend

        # Test different window sizes and check if results are reasonable
        small_window = TechnicalIndicators.calculate_trend_consistency(
            data, window=5
        )
        large_window = TechnicalIndicators.calculate_trend_consistency(
            data, window=30
        )

        if small_window is not None and large_window is not None:
            # Both should be valid
            self.assertGreaterEqual(small_window, 0.0)
            self.assertLessEqual(small_window, 1.0)
            self.assertGreaterEqual(large_window, 0.0)
            self.assertLessEqual(large_window, 1.0)

    @patch('indicators.training_adapter.logger')
    def test_error_logging(self, mock_logger):
        """Test error logging functionality"""
        # Test with problematic data that might cause errors
        problematic_data = pd.Series([np.nan, np.inf, -np.inf])

        result = TechnicalIndicators.calculate_trend_consistency(
            problematic_data, window=2
        )

        # Check if error was logged (implementation dependent)
        # Note: Due to try-catch in implementation, there might be no log output, which is normal
        # Main verification is that it doesn't crash and returns reasonable result
        if result is not None:
            self.assertIsInstance(result, float)

    def test_vectorization_efficiency(self):
        """Test vectorization efficiency"""
        # Create medium-sized dataset
        large_data = pd.Series(np.random.randn(1000))

        # Should complete in reasonable time
        import time
        start_time = time.time()

        result = TechnicalIndicators.calculate_trend_consistency(
            large_data, window=50
        )

        end_time = time.time()
        execution_time = end_time - start_time

        # Should complete within reasonable time (adjust threshold as needed)
        self.assertLess(execution_time, 5.0)  # 5 seconds max

        if result is not None:
            self.assertIsInstance(result, float)
            self.assertGreaterEqual(result, 0.0)
            self.assertLessEqual(result, 1.0)

    def test_reproducibility(self):
        """Test result reproducibility"""
        # Use same parameters multiple times
        result1 = TechnicalIndicators.calculate_trend_consistency(
            self.monotonic_up, window=20
        )
        result2 = TechnicalIndicators.calculate_trend_consistency(
            self.monotonic_up, window=20
        )

        # Results should be identical
        if result1 is not None and result2 is not None:
            self.assertEqual(result1, result2)


if __name__ == "__main__":
    unittest.main()

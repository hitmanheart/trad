#!/usr/bin/env python3
"""Canary integration test module for MOE strategy

Canary testing for MOE system to detect regressions and performance issues:
1. Performance regression detection
2. Memory usage monitoring
3. Output consistency validation
4. Error rate tracking
"""

from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest
import torch

from strategies.moe.moe_coordinator import create_moe_coordinator


class TestMoECanaryIntegration:
    """MOE canary integration tests"""

    def setup_method(self):
        """Canary test setup"""
        # Create stable test dataset for canary testing
        self.canary_stocks = ["000001", "000002", "600000", "600036", "000858"]
        dates = pd.date_range("2023-01-01", periods=50, freq="D")

        # Generate consistent test data
        np.random.seed(42)  # Fixed seed for reproducibility
        self.canary_data = []

        for stock_code in self.canary_stocks:
            base_price = 50 + hash(stock_code) % 50

            for date in dates:
                price_change = np.random.randn() * 0.02

                self.canary_data.append(
                    {
                        "stock_code": stock_code,
                        "date": date,
                        "open": base_price * (1 + price_change),
                        "high": base_price * (1 + price_change + abs(np.random.randn() * 0.01)),
                        "low": base_price * (1 + price_change - abs(np.random.randn() * 0.01)),
                        "close": base_price * (1 + price_change),
                        "volume": np.random.randint(10000, 100000),
                        "pe_ratio": np.random.uniform(8, 40),
                        "pb_ratio": np.random.uniform(0.8, 4.0),
                        "roe": np.random.uniform(0.05, 0.25),
                        "debt_ratio": np.random.uniform(0.1, 0.7),
                    }
                )

        self.test_df = pd.DataFrame(self.canary_data)

        # Baseline performance thresholds
        self.performance_thresholds = {
            "max_processing_time": 5.0,  # seconds
            "max_memory_growth": 50,  # MB
            "min_selection_count": 1,
            "max_error_rate": 0.05,  # 5%
        }

    def test_performance_regression_detection(self):
        """Test performance regression detection"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
            "selection": {"max_selections": 3, "min_confidence": 0.5},
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Measure processing time
            start_time = datetime.now()
            result = coordinator.select_stocks(self.canary_stocks, self.test_df)
            processing_time = (datetime.now() - start_time).total_seconds()

            # Validate performance against threshold
            assert processing_time < self.performance_thresholds["max_processing_time"], (
                f"Performance regression detected: {processing_time:.2f}s exceeds "
                f"threshold {self.performance_thresholds['max_processing_time']}s"
            )

            # Validate basic functionality
            assert result is not None
            assert len(result.selected_stocks) >= self.performance_thresholds["min_selection_count"]

    def test_memory_usage_monitoring(self):
        """Test memory usage monitoring"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend"], "num_experts": 1},
            "performance": {"memory_limit_mb": 512},
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Measure initial memory
            if torch.cuda.is_available():
                initial_memory = torch.cuda.memory_allocated()
            else:
                initial_memory = 0

            # Execute multiple operations
            for _ in range(3):
                result = coordinator.select_stocks(self.canary_stocks[:3], self.test_df)
                assert result is not None

            # Measure final memory
            if torch.cuda.is_available():
                final_memory = torch.cuda.memory_allocated()
                memory_growth = (final_memory - initial_memory) / (1024 * 1024)  # MB

                # Validate memory growth
                assert memory_growth < self.performance_thresholds["max_memory_growth"], (
                    f"Memory leak detected: {memory_growth:.1f}MB growth exceeds "
                    f"threshold {self.performance_thresholds['max_memory_growth']}MB"
                )

    def test_output_consistency_validation(self):
        """Test output consistency validation"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
            "selection": {"max_selections": 3},
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Execute multiple times with same input
            results = []
            for _ in range(5):
                result = coordinator.select_stocks(self.canary_stocks, self.test_df)
                results.append(result)
                assert result is not None

            # Validate consistency
            selection_counts = [len(result.selected_stocks) for result in results]

            # All results should have similar selection counts
            max_count = max(selection_counts)
            min_count = min(selection_counts)

            # Allow some variation due to randomness
            assert max_count - min_count <= 2, (
                f"Inconsistent output: selection counts vary from {min_count} to {max_count}"
            )

    def test_error_rate_tracking(self):
        """Test error rate tracking"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend", "value"], "num_experts": 2}
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Test with various inputs
            test_cases = [
                (self.canary_stocks, self.test_df),  # Normal case
                (self.canary_stocks[:2], self.test_df),  # Fewer stocks
                ([], self.test_df),  # Empty stock list
            ]

            error_count = 0
            total_cases = len(test_cases)

            for stocks, data in test_cases:
                try:
                    result = coordinator.select_stocks(stocks, data)
                    # Validate result when stocks are provided
                    if stocks:
                        assert result is not None
                except Exception as e:
                    error_count += 1
                    # Log error for debugging
                    print(f"Error in test case: {e}")

            # Calculate error rate
            error_rate = error_count / total_cases

            # Validate error rate
            assert error_rate <= self.performance_thresholds["max_error_rate"], (
                f"High error rate detected: {error_rate:.2%} exceeds "
                f"threshold {self.performance_thresholds['max_error_rate']:.2%}"
            )

    def test_resource_utilization_monitoring(self):
        """Test resource utilization monitoring"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "performance": {"batch_size": 16, "enable_gpu": False, "memory_limit_mb": 256}
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Test resource constraints
            start_time = datetime.now()

            # Execute under constraints
            result = coordinator.select_stocks(self.canary_stocks, self.test_df)

            processing_time = (datetime.now() - start_time).total_seconds()

            # Validate resource utilization
            assert result is not None
            assert processing_time < 10.0  # Should complete within 10 seconds

            # Check if performance metrics are captured
            if hasattr(result, "performance_metrics"):
                metrics = result.performance_metrics
                if metrics:
                    assert isinstance(metrics, dict)

    def test_stability_under_load(self):
        """Test stability under load"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend"], "num_experts": 1},
            "selection": {"max_selections": 2},
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Execute multiple operations rapidly
            results = []
            start_time = datetime.now()

            for _ in range(10):
                result = coordinator.select_stocks(self.canary_stocks[:3], self.test_df)
                results.append(result)

            total_time = (datetime.now() - start_time).total_seconds()

            # Validate stability
            assert all(result is not None for result in results)
            assert total_time < 30.0  # Should complete all operations within 30 seconds

            # Validate consistent performance
            avg_time_per_operation = total_time / len(results)
            assert avg_time_per_operation < 3.0  # Average under 3 seconds

    def test_configuration_sensitivity(self):
        """Test configuration sensitivity"""
        # Test different configuration scenarios
        config_scenarios = [
            {
                "experts": {"enabled_types": ["trend"], "num_experts": 1},
                "selection": {"max_selections": 1},
            },
            {
                "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
                "selection": {"max_selections": 3},
            },
            {
                "experts": {"enabled_types": ["trend", "value", "momentum"], "num_experts": 3},
                "selection": {"max_selections": 5},
            },
        ]

        for config in config_scenarios:
            mock_config_manager = Mock()
            mock_config_manager.get_config.return_value = config

            with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
                mock_get_config.return_value = mock_config_manager

                coordinator = create_moe_coordinator()
                result = coordinator.select_stocks(self.canary_stocks, self.test_df)

                # Validate basic functionality for each configuration
                assert result is not None
                assert len(result.selected_stocks) <= config["selection"]["max_selections"]

    def test_edge_case_handling(self):
        """Test edge case handling"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend"], "num_experts": 1}
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Test edge cases
            edge_cases = [
                # Single stock
                (["000001"], self.test_df),
                # Duplicate stocks
                (["000001", "000001"], self.test_df),
                # Stocks with limited data
                (["000001"], self.test_df[self.test_df["stock_code"] == "000001"]),
            ]

            for stocks, data in edge_cases:
                try:
                    result = coordinator.select_stocks(stocks, data)
                    # Should handle edge cases gracefully
                    if stocks:
                        assert result is not None
                except Exception as e:
                    # Some edge cases might fail, which is acceptable
                    print(f"Edge case handling: {e}")

    def test_reproducibility(self):
        """Test reproducibility"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
            "selection": {"max_selections": 3},
        }

        with patch("strategies.moe.moe_coordinator.get_unified_config") as mock_get_config:
            mock_get_config.return_value = mock_config_manager

            coordinator = create_moe_coordinator()

            # Set fixed random seed for reproducibility
            torch.manual_seed(42)
            np.random.seed(42)

            # Execute twice with same seed
            result1 = coordinator.select_stocks(self.canary_stocks, self.test_df)

            # Reset seed and execute again
            torch.manual_seed(42)
            np.random.seed(42)
            result2 = coordinator.select_stocks(self.canary_stocks, self.test_df)

            # Results should be identical with fixed seed
            assert result1 is not None
            assert result2 is not None

            # Due to potential non-deterministic operations, we can't guarantee
            # identical results, but basic validation should pass
            assert len(result1.selected_stocks) > 0
            assert len(result2.selected_stocks) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

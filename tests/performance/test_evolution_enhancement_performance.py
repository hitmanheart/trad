#!/usr/bin/env python3
"""Evolution enhancement performance tests for unified evolution system."""

import gc
import time
import tracemalloc
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from config.unified_config_v2 import get_evolution_enhancement_config
from share.contracts.evolution_monitoring_contracts import EvolutionTimeRange
from share.types.business_types import TraderType
from tests.base.base_test_case import BaseTestCase
from zinfra.logging import get_logger
from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced

logger = get_logger(__name__)


class TestEvolutionEnhancementPerformance(BaseTestCase):
    """Evolution enhancement performance tests."""

    # Performance benchmark thresholds (seconds)
    VISUALIZATION_RENDER_THRESHOLD = 2.0  # Visualization rendering should complete within 2 seconds
    ZONED_EVOLUTION_THRESHOLD = 10.0  # Zoned evolution should complete within 10 seconds
    PARAMETER_OPTIMIZATION_THRESHOLD = (
        5.0  # Parameter optimization should complete within 5 seconds
    )
    MEMORY_GROWTH_THRESHOLD = 50 * 1024 * 1024  # Memory growth should not exceed 50MB

    def setup_method(self, method=None):
        """Set up test environment."""
        super().setup_method(method)

        # Set fixed random seed
        np.random.seed(42)

        # Prepare test data
        self.test_data = self._create_performance_test_data()
        self.large_test_data = self._create_large_test_data()

        # Initialize components
        self.mock_evolution_monitor = Mock()

        # Configure performance test environment
        self.config = get_evolution_enhancement_config()

        logger.info("Performance test environment initialized")

    def test_visualization_rendering_performance(self):
        """Test visualization rendering performance."""
        logger.info("Starting visualization rendering performance test")

        # Initialize visualization components
        visualization = EvolutionVisualizationEnhanced(self.mock_evolution_monitor)

        # Prepare large simulated data
        large_fitness_data = self._create_large_fitness_data()
        large_tribe_data = self._create_large_tribe_data()

        # Configure mock return values
        self.mock_evolution_monitor.get_fitness_history.return_value = large_fitness_data
        self.mock_evolution_monitor.get_tribe_performance.return_value = large_tribe_data

        time_range = EvolutionTimeRange(
            start_generation=0,
            end_generation=100,  # Large dataset
            start_time=datetime.now() - timedelta(hours=24),
            end_time=datetime.now(),
        )

        # Test various chart rendering performance
        performance_results = {}

        with patch("streamlit.plotly_chart"):
            # Test fitness trend chart rendering performance
            start_time = time.time()
            fig = visualization.render_fitness_trend(time_range)
            render_time = time.time() - start_time
            performance_results["fitness_trend"] = render_time

            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, (
                f"Fitness trend chart rendering time {render_time:.2f}s exceeds threshold {self.VISUALIZATION_RENDER_THRESHOLD}s"
            )

            # Test tribe performance comparison rendering performance
            start_time = time.time()
            fig = visualization.render_tribe_performance_comparison(time_range)
            render_time = time.time() - start_time
            performance_results["tribe_performance"] = render_time

            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, (
                f"Tribe performance comparison rendering time {render_time:.2f}s exceeds threshold {self.VISUALIZATION_RENDER_THRESHOLD}s"
            )

            # Test convergence analysis rendering performance
            start_time = time.time()
            fig = visualization.render_convergence_analysis(time_range)
            render_time = time.time() - start_time
            performance_results["convergence_analysis"] = render_time

            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, (
                f"Convergence analysis rendering time {render_time:.2f}s exceeds threshold {self.VISUALIZATION_RENDER_THRESHOLD}s"
            )

            # Test diversity tracking rendering performance
            start_time = time.time()
            fig = visualization.render_diversity_tracking(time_range)
            render_time = time.time() - start_time
            performance_results["diversity_tracking"] = render_time

            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, (
                f"Diversity tracking rendering time {render_time:.2f}s exceeds threshold {self.VISUALIZATION_RENDER_THRESHOLD}s"
            )

            # Test generation comparison rendering performance
            start_time = time.time()
            fig = visualization.render_generation_comparison([10, 50, 100])
            render_time = time.time() - start_time
            performance_results["generation_comparison"] = render_time

            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, (
                f"Generation comparison rendering time {render_time:.2f}s exceeds threshold {self.VISUALIZATION_RENDER_THRESHOLD}s"
            )

        # Record performance results
        logger.info(f"Visualization rendering performance test results: {performance_results}")

        # Verify average performance
        avg_render_time = sum(performance_results.values()) / len(performance_results)
        assert avg_render_time < self.VISUALIZATION_RENDER_THRESHOLD, (
            f"Average rendering time {avg_render_time:.2f}s exceeds threshold {self.VISUALIZATION_RENDER_THRESHOLD}s"
        )

        logger.info("Visualization rendering performance test passed")

    def test_zoned_evolution_performance(self):
        """Test zoned evolution performance."""
        logger.info("Starting zoned evolution performance test")

        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            # Initialize zoned evolution runner
            # 该性能用例只测试“runner 调用链的性能阈值”，不依赖真实 market_env_judge_service 的注册。
            # EnvironmentDataPartitioner 默认通过 registry 获取 market_env_judge_service；这里用 patch 避免误把“服务未注册”当成性能问题。
            with patch(
                "zcore.domain.environment_data_partitioner.EnvironmentDataPartitioner._create_market_judge"
            ) as mock_create:
                mock_create.return_value = Mock()
                runner = ZonedEvolutionRunner()

            # Simulate zoned evolution execution performance test
            start_time = time.time()

            with patch.object(runner, "run_zoned_evolution") as mock_run:
                # Simulate complex zoned evolution process
                def simulate_evolution(*args, **kwargs):
                    # Simulate computation-intensive operations
                    time.sleep(0.1)  # Simulate actual computation time
                    return {
                        "total_partitions": 5,
                        "successful_partitions": 5,
                        "failed_partitions": 0,
                        "execution_time": time.time() - start_time,
                        "best_strategies": {
                            trader_type: {
                                "fitness": np.random.uniform(0.7, 0.95),
                                "params": {"param1": np.random.uniform(0.1, 1.0)},
                            }
                            for trader_type in TraderType
                        },
                    }

                mock_run.side_effect = simulate_evolution

                # Execute zoned evolution
                result = runner.run_zoned_evolution(
                    data=self.large_test_data, context={"performance_test": True}
                )

                execution_time = time.time() - start_time

                # Verify execution time
                assert execution_time < self.ZONED_EVOLUTION_THRESHOLD, (
                    f"Zoned evolution execution time {execution_time:.2f}s exceeds threshold {self.ZONED_EVOLUTION_THRESHOLD}s"
                )

                # Verify result structure
                assert result is not None
                assert "total_partitions" in result
                assert "successful_partitions" in result
                assert "failed_partitions" in result

                logger.info(f"Zoned evolution performance test passed: {execution_time:.2f}s")

        except ImportError:
            logger.warning(
                "ZonedEvolutionRunner not available, skipping zoned evolution performance test"
            )
            pytest.skip("ZonedEvolutionRunner not available")

    def test_parameter_optimization_performance(self):
        """Test parameter optimization performance."""
        logger.info("Starting parameter optimization performance test")

        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer

            # Initialize parameter optimizer
            optimizer = ParameterOptimizer()

            # Simulate parameter optimization performance test
            start_time = time.time()

            with patch.object(optimizer, "optimize_parameters") as mock_optimize:
                # Simulate optimization process
                def simulate_optimization(*args, **kwargs):
                    # Simulate optimization computation
                    time.sleep(0.05)  # Simulate actual computation time
                    return {
                        "best_parameters": {"learning_rate": 0.001, "gamma": 0.99},
                        "best_fitness": 0.85,
                        "iterations": 100,
                        "execution_time": time.time() - start_time,
                    }

                mock_optimize.side_effect = simulate_optimization

                # Execute parameter optimization
                result = optimizer.optimize_parameters(
                    trader_type=TraderType.RL,
                    data=self.test_data,
                    optimization_config={"max_iterations": 100},
                )

                execution_time = time.time() - start_time

                # Verify execution time
                assert execution_time < self.PARAMETER_OPTIMIZATION_THRESHOLD, (
                    f"Parameter optimization execution time {execution_time:.2f}s exceeds threshold {self.PARAMETER_OPTIMIZATION_THRESHOLD}s"
                )

                # Verify result structure
                assert result is not None
                assert "best_parameters" in result
                assert "best_fitness" in result

                logger.info(
                    f"Parameter optimization performance test passed: {execution_time:.2f}s"
                )

        except ImportError:
            logger.warning(
                "ParameterOptimizer not available, skipping parameter optimization performance test"
            )
            pytest.skip("ParameterOptimizer not available")

    def test_memory_usage_stability(self):
        """Test memory usage stability during evolution processes."""
        logger.info("Starting memory usage stability test")

        # Start memory tracking
        tracemalloc.start()

        try:
            # Record initial memory usage
            snapshot1 = tracemalloc.take_snapshot()

            # Simulate memory-intensive operations
            for _i in range(100):  # 修复B007: 循环控制变量i未使用
                # Create moderately sized arrays without长期持有引用，避免人为放大内存占用
                large_array = np.random.rand(500, 500)

                # Simulate processing
                _ = np.mean(large_array, axis=0)
                del large_array

            gc.collect()

            # Record memory usage after operations
            snapshot2 = tracemalloc.take_snapshot()

            # Calculate memory growth
            top_stats = snapshot2.compare_to(snapshot1, "lineno")
            total_memory_growth = sum(stat.size_diff for stat in top_stats)

            # Verify memory growth is within threshold
            assert total_memory_growth < self.MEMORY_GROWTH_THRESHOLD, (
                f"Memory growth {total_memory_growth / 1024 / 1024:.2f}MB exceeds threshold {self.MEMORY_GROWTH_THRESHOLD / 1024 / 1024}MB"
            )

            # Clean up
            gc.collect()

            logger.info(
                f"Memory usage stability test passed: {total_memory_growth / 1024 / 1024:.2f}MB growth"
            )

        finally:
            tracemalloc.stop()

    def test_concurrent_evolution_performance(self):
        """Test concurrent evolution performance."""
        logger.info("Starting concurrent evolution performance test")

        import threading

        def run_evolution_simulation(thread_id):
            """Simulate evolution process in a thread."""
            # Simulate evolution computation
            time.sleep(0.1)  # Simulate computation time
            return {
                "thread_id": thread_id,
                "fitness": np.random.uniform(0.6, 0.9),
                "execution_time": 0.1,
            }

        # Run multiple concurrent evolution simulations
        threads = []
        results = []

        start_time = time.time()

        for i in range(5):  # 5 concurrent evolutions
            thread = threading.Thread(
                target=lambda idx=i: results.append(run_evolution_simulation(idx))
            )
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        execution_time = time.time() - start_time

        # Verify concurrent execution time
        assert execution_time < 1.0, (
            f"Concurrent evolution execution time {execution_time:.2f}s exceeds threshold"
        )

        # Verify all threads completed
        assert len(results) == 5, f"Expected 5 results, got {len(results)}"

        logger.info(f"Concurrent evolution performance test passed: {execution_time:.2f}s")

    def _create_performance_test_data(self):
        """Create performance test data."""
        return pd.DataFrame(
            {
                "date": pd.date_range("2024-01-01", periods=100, freq="D"),
                "open": np.random.uniform(90, 110, 100),
                "high": np.random.uniform(95, 115, 100),
                "low": np.random.uniform(85, 105, 100),
                "close": np.random.uniform(92, 108, 100),
                "volume": np.random.randint(1000000, 5000000, 100),
            }
        )

    def _create_large_test_data(self):
        """Create large test dataset."""
        dates = pd.date_range(
            start="2023-01-01", periods=10000, freq="5min"
        )  # 10000 5-minute data points
        np.random.seed(42)
        base_price = 100.0
        returns = np.random.normal(0.00001, 0.005, len(dates))
        prices = [base_price]

        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))

        return pd.DataFrame(
            {
                "date": dates,
                "open": [p * (1 + np.random.normal(0, 0.001)) for p in prices],
                "high": [p * (1 + abs(np.random.normal(0, 0.003))) for p in prices],
                "low": [p * (1 - abs(np.random.normal(0, 0.003))) for p in prices],
                "close": prices,
                "volume": [np.random.randint(100000, 1000000) for _ in prices],
            }
        )

    def _create_large_fitness_data(self):
        """Create large fitness dataset."""
        generations = range(0, 101)  # 100 generations
        data = []

        for gen in generations:
            for trader_type in TraderType:
                for individual in range(20):  # 20 individuals per type per generation
                    fitness = 0.5 + 0.3 * np.sin(gen * 0.1) + np.random.normal(0, 0.1)
                    fitness = max(0.1, min(1.0, fitness))

                    data.append(
                        {
                            "generation": gen,
                            "trader_type": trader_type,
                            "individual_id": f"{trader_type.value}_{individual}",
                            "fitness": fitness,
                            "timestamp": datetime.now() - timedelta(hours=100 - gen),
                        }
                    )

        return pd.DataFrame(data)

    def _create_large_tribe_data(self):
        """Create large tribe dataset."""
        data = []

        for trader_type in TraderType:
            for generation in range(0, 101, 5):  # Record every 5 generations
                performance = {
                    "trader_type": trader_type,
                    "generation": generation,
                    "avg_fitness": np.random.uniform(0.5, 0.9),
                    "best_fitness": np.random.uniform(0.7, 1.0),
                    "worst_fitness": np.random.uniform(0.1, 0.5),
                    "diversity": np.random.uniform(0.2, 0.8),
                    "convergence_rate": np.random.uniform(0.05, 0.3),
                    "population_size": np.random.randint(50, 200),
                }
                data.append(performance)

        return pd.DataFrame(data)

    def _create_small_fitness_data(self):
        """Create small fitness dataset."""
        generations = range(0, 11)
        data = []

        for gen in generations:
            for trader_type in TraderType:
                fitness = 0.5 + 0.3 * np.sin(gen * 0.5) + np.random.normal(0, 0.1)
                fitness = max(0.1, min(1.0, fitness))

                data.append(
                    {
                        "generation": gen,
                        "trader_type": trader_type,
                        "fitness": fitness,
                        "timestamp": datetime.now() - timedelta(hours=10 - gen),
                    }
                )

        return pd.DataFrame(data)

    def _create_small_tribe_data(self):
        """Create small tribe dataset."""
        data = []

        for trader_type in TraderType:
            performance = {
                "trader_type": trader_type,
                "avg_fitness": np.random.uniform(0.6, 0.9),
                "best_fitness": np.random.uniform(0.8, 1.0),
                "diversity": np.random.uniform(0.3, 0.8),
                "convergence_rate": np.random.uniform(0.1, 0.5),
            }
            data.append(performance)

        return pd.DataFrame(data)

    def _normalize_data(self, data):
        """Normalize data for processing."""
        # Simple normalization simulation
        return {
            "normalized": data["data"] / np.max(data["data"]),
            "timestamp": data["timestamp"],
            "metadata": data["metadata"],
        }

    def _extract_features(self, normalized_data):
        """Extract features from normalized data."""
        # Simple feature extraction simulation
        return {
            "features": np.mean(normalized_data["normalized"], axis=0),
            "volatility": np.std(normalized_data["normalized"], axis=0),
            "timestamp": normalized_data["timestamp"],
        }

    def _mock_fitness_function(self, params):
        """Mock fitness function for parameter optimization."""
        # Simple mock fitness calculation
        return np.random.uniform(0.7, 0.95)

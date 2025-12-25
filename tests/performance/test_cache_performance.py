import statistics
import time
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager
from zinfra.persistence.unified_data_manager import UnifiedDataManager


class TestCachePerformance:
    """Cache performance tests"""

    def setup_method(self):
        """Test setup"""
        self.performance_metrics = {}
        self.cache_hit_rates = {}

    def test_cache_compatibility_adapter_performance(self):
        """Test cache compatibility adapter performance"""
        mock_cache_manager = Mock()
        mock_cache_manager.get.return_value = "cached_value"
        mock_cache_manager.set.return_value = True

        adapter = CacheCompatibilityAdapter(mock_cache_manager)

        # Test get operation performance
        operations = 10000
        start_time = time.perf_counter()

        for i in range(operations):
            adapter.get(f"key_{i}", "default")

        get_duration = time.perf_counter() - start_time

        # Test set operation performance
        start_time = time.perf_counter()

        for i in range(operations):
            adapter.set(f"key_{i}", f"value_{i}")

        set_duration = time.perf_counter() - start_time

        # Performance assertions
        assert get_duration < 1.0, f"Get operations took too long: {get_duration:.3f}s"
        assert set_duration < 1.0, f"Set operations took too long: {set_duration:.3f}s"

        # Record performance metrics
        self.performance_metrics["adapter_get_ops_per_sec"] = operations / get_duration
        self.performance_metrics["adapter_set_ops_per_sec"] = operations / set_duration

    def test_unified_data_manager_cache_performance(self):
        """Test unified data manager cache performance"""
        # UnifiedDataManager no longer depends on legacy `core.data.unified_data_manager.ServiceLocator`.
        # For performance tests, we isolate the hot path by stubbing the underlying load method.
        manager = UnifiedDataManager(
            base_path="/tmp/udm_data_perf",
            cache_dir="/tmp/udm_cache_perf",
            data_loader=Mock(),
        )

        cached_df = pd.DataFrame({"price": [1.0, 2.0, 3.0]})
        with patch.object(manager, "load_stock_data", return_value=cached_df):
            operations = 500
            start_time = time.perf_counter()

            for i in range(operations):
                manager.get_data(f"symbol_{i}", "1d")

            cached_duration = time.perf_counter() - start_time

        # Performance assertions
        assert cached_duration < 2.0, f"Cached data retrieval took too long: {cached_duration:.3f}s"

        # Record performance metrics
        self.performance_metrics["data_manager_cached_ops_per_sec"] = operations / cached_duration

    def test_cache_hit_rate_performance(self):
        """Test cache hit rate performance"""
        mock_cache_manager = Mock()

        # Mock cache hits and misses
        cache_responses = ["hit"] * 800 + [None] * 200  # 80% hit rate
        mock_cache_manager.get.side_effect = cache_responses

        adapter = CacheCompatibilityAdapter(mock_cache_manager)

        hits = 0
        total_requests = 1000

        start_time = time.perf_counter()
        for i in range(total_requests):
            result = adapter.get(f"key_{i}", None)
            if result == "hit":
                hits += 1
        duration = time.perf_counter() - start_time

        hit_rate = hits / total_requests

        # Cache hit rate assertions
        assert hit_rate >= 0.75, f"Cache hit rate too low: {hit_rate:.2%}"
        assert duration < 1.5, f"Cache query took too long: {duration:.3f}s"

        # Record cache hit rate
        self.cache_hit_rates["adapter_hit_rate"] = hit_rate

    def test_cache_strategy_manager_performance(self):
        """Test cache strategy manager performance"""
        strategy_manager = get_cache_strategy_manager()

        # Test strategy retrieval performance
        operations = 1000
        start_time = time.perf_counter()

        for i in range(operations):
            strategy = strategy_manager.get_strategy(f"data_type_{i % 10}")
            assert strategy is not None

        strategy_duration = time.perf_counter() - start_time

        # Performance assertions
        assert strategy_duration < 0.5, (
            f"Strategy retrieval took too long: {strategy_duration:.3f}s"
        )

        # Record performance metrics
        self.performance_metrics["strategy_manager_ops_per_sec"] = operations / strategy_duration

    def test_concurrent_cache_performance(self):
        """Test concurrent cache performance"""
        import queue
        import threading

        mock_cache_manager = Mock()
        mock_cache_manager.get.return_value = "cached_value"
        mock_cache_manager.set.return_value = True

        adapter = CacheCompatibilityAdapter(mock_cache_manager)

        results_queue = queue.Queue()
        thread_count = 10
        operations_per_thread = 100

        def cache_worker(thread_id):
            start_time = time.perf_counter()
            for i in range(operations_per_thread):
                adapter.get(f"thread_{thread_id}_key_{i}", "default")
                adapter.set(f"thread_{thread_id}_key_{i}", f"value_{i}")
            duration = time.perf_counter() - start_time
            results_queue.put(duration)

        # Start concurrent threads
        threads = []
        overall_start = time.perf_counter()

        for thread_id in range(thread_count):
            thread = threading.Thread(target=cache_worker, args=(thread_id,))
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        overall_duration = time.perf_counter() - overall_start

        # Collect results
        thread_durations = []
        while not results_queue.empty():
            thread_durations.append(results_queue.get())

        # Performance assertions
        assert overall_duration < 5.0, (
            f"Concurrent operations took too long: {overall_duration:.3f}s"
        )
        assert len(thread_durations) == thread_count, "Some threads did not complete"

        avg_thread_duration = statistics.mean(thread_durations)
        assert avg_thread_duration < 2.0, (
            f"Average thread duration too long: {avg_thread_duration:.3f}s"
        )

        # Record concurrent performance metrics
        total_operations = thread_count * operations_per_thread * 2  # get + set
        self.performance_metrics["concurrent_ops_per_sec"] = total_operations / overall_duration

    def test_memory_usage_performance(self):
        """Test memory usage performance"""
        import os

        import psutil

        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB

        mock_cache_manager = Mock()
        mock_cache_manager.get.return_value = "x" * 1000  # 1KB data

        adapter = CacheCompatibilityAdapter(mock_cache_manager)

        # Execute many cache operations
        operations = 10000
        for i in range(operations):
            adapter.get(f"key_{i}", "default")

        final_memory = process.memory_info().rss / 1024 / 1024  # MB
        memory_increase = final_memory - initial_memory

        # Memory usage assertions (should not have significant memory leak)
        assert memory_increase < 50, f"Memory usage increased too much: {memory_increase:.2f}MB"

        # Record memory usage metrics
        self.performance_metrics["memory_increase_mb"] = memory_increase

    def test_cache_performance_regression(self):
        """Test cache performance regression"""
        # Baseline performance metrics (these values should be based on historical performance data)
        performance_baselines = {
            "min_adapter_get_ops_per_sec": 50000,
            "min_adapter_set_ops_per_sec": 40000,
            "min_data_manager_cached_ops_per_sec": 1000,
            "min_cache_hit_rate": 0.75,
            "max_memory_increase_mb": 50,
        }

        # Run all performance tests to collect metrics
        self.test_cache_compatibility_adapter_performance()
        self.test_unified_data_manager_cache_performance()
        self.test_cache_hit_rate_performance()
        self.test_memory_usage_performance()

        # Check performance regression
        if "adapter_get_ops_per_sec" in self.performance_metrics:
            assert (
                self.performance_metrics["adapter_get_ops_per_sec"]
                >= performance_baselines["min_adapter_get_ops_per_sec"]
            ), (
                f"Get operation performance regression: {self.performance_metrics['adapter_get_ops_per_sec']:.0f} < {performance_baselines['min_adapter_get_ops_per_sec']}"
            )

        if "adapter_set_ops_per_sec" in self.performance_metrics:
            assert (
                self.performance_metrics["adapter_set_ops_per_sec"]
                >= performance_baselines["min_adapter_set_ops_per_sec"]
            ), (
                f"Set operation performance regression: {self.performance_metrics['adapter_set_ops_per_sec']:.0f} < {performance_baselines['min_adapter_set_ops_per_sec']}"
            )

        if "data_manager_cached_ops_per_sec" in self.performance_metrics:
            assert (
                self.performance_metrics["data_manager_cached_ops_per_sec"]
                >= performance_baselines["min_data_manager_cached_ops_per_sec"]
            ), (
                f"Data manager cache performance regression: {self.performance_metrics['data_manager_cached_ops_per_sec']:.0f} < {performance_baselines['min_data_manager_cached_ops_per_sec']}"
            )

        if "adapter_hit_rate" in self.cache_hit_rates:
            assert (
                self.cache_hit_rates["adapter_hit_rate"]
                >= performance_baselines["min_cache_hit_rate"]
            ), (
                f"Cache hit rate regression: {self.cache_hit_rates['adapter_hit_rate']:.2%} < {performance_baselines['min_cache_hit_rate']:.2%}"
            )

        if "memory_increase_mb" in self.performance_metrics:
            assert (
                self.performance_metrics["memory_increase_mb"]
                <= performance_baselines["max_memory_increase_mb"]
            ), (
                f"Memory usage regression: {self.performance_metrics['memory_increase_mb']:.2f}MB > {performance_baselines['max_memory_increase_mb']}MB"
            )

    def teardown_method(self):
        """Test cleanup"""
        # Output performance metrics for monitoring
        if self.performance_metrics:
            print(f"\nPerformance metrics: {self.performance_metrics}")
        if self.cache_hit_rates:
            print(f"Cache hit rates: {self.cache_hit_rates}")


if __name__ == "__main__":
    import pytest

    pytest.main([__file__, "-v"])

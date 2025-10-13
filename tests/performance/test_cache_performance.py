"""
缓存性能验证测试
验证缓存优化后的性能指标是否达标，缓存命中率是否提升
"""
import statistics
import time
from unittest.mock import Mock, patch

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
from zinfra.di.service_locator import ServiceLocator
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager
from zinfra.persistence.unified_data_manager import UnifiedDataManager


class TestCachePerformance:
    """缓存性能测试"""
    
    def setup_method(self):
        """测试设置"""
        self.performance_metrics = {}
        self.cache_hit_rates = {}

    def test_cache_compatibility_adapter_performance(self):
        """测试CacheCompatibilityAdapter性能"""
        mock_cache_manager = Mock()
        mock_cache_manager.get.return_value = "cached_value"
        mock_cache_manager.exists.return_value = True
        
        adapter = CacheCompatibilityAdapter(mock_cache_manager)
        
        # 性能基准测试
        operations = 1000
        
        # 测试get操作性能
        start_time = time.perf_counter()
        for i in range(operations):
            adapter.get(f"key_{i}", "default")
        get_duration = time.perf_counter() - start_time
        
        # 测试set操作性能
        start_time = time.perf_counter()
        for i in range(operations):
            adapter.set(f"key_{i}", f"value_{i}")
        set_duration = time.perf_counter() - start_time
        
        # 测试exists操作性能
        start_time = time.perf_counter()
        for i in range(operations):
            adapter.exists(f"key_{i}")
        exists_duration = time.perf_counter() - start_time
        
        # 性能断言（每个操作应该在合理时间内完成）
        assert get_duration < 1.0, f"Get操作耗时过长: {get_duration:.3f}s"
        assert set_duration < 1.0, f"Set操作耗时过长: {set_duration:.3f}s"
        assert exists_duration < 1.0, f"Exists操作耗时过长: {exists_duration:.3f}s"
        
        # 记录性能指标
        self.performance_metrics["adapter_get_ops_per_sec"] = operations / get_duration
        self.performance_metrics["adapter_set_ops_per_sec"] = operations / set_duration
        self.performance_metrics["adapter_exists_ops_per_sec"] = operations / exists_duration

    def test_unified_data_manager_cache_performance(self):
        """测试UnifiedDataManager缓存性能"""
        with patch.object(ServiceLocator, 'get_instance') as mock_locator:
            mock_service_locator = Mock()
            mock_locator.return_value = mock_service_locator
            
            # 模拟缓存服务
            mock_cache_service = Mock()
            mock_cache_service.get.return_value = {"data": "cached_data"}
            mock_cache_service.exists.return_value = True
            mock_service_locator.get_service.return_value = mock_cache_service
            
            manager = UnifiedDataManager()
            
            # 测试数据获取性能（缓存命中）
            operations = 500
            start_time = time.perf_counter()
            
            for i in range(operations):
                manager.get_data(f"symbol_{i}", "1d")
            
            cached_duration = time.perf_counter() - start_time
            
            # 性能断言
            assert cached_duration < 2.0, f"缓存数据获取耗时过长: {cached_duration:.3f}s"
            
            # 记录性能指标
            self.performance_metrics["data_manager_cached_ops_per_sec"] = operations / cached_duration

    def test_cache_hit_rate_performance(self):
        """测试缓存命中率性能"""
        mock_cache_manager = Mock()
        
        # 模拟缓存命中和未命中
        cache_responses = ["hit"] * 800 + [None] * 200  # 80%命中�?        mock_cache_manager.get.side_effect = cache_responses
        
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
        
        # 缓存命中率断言
        assert hit_rate >= 0.75, f"缓存命中率过�? {hit_rate:.2%}"
        assert duration < 1.5, f"缓存查询耗时过长: {duration:.3f}s"
        
        # 记录缓存命中�?        self.cache_hit_rates["adapter_hit_rate"] = hit_rate

    def test_cache_strategy_manager_performance(self):
        """测试缓存策略管理器性能"""
        strategy_manager = get_cache_strategy_manager()
        
        # 测试策略获取性能
        operations = 1000
        start_time = time.perf_counter()
        
        for i in range(operations):
            strategy = strategy_manager.get_strategy(f"data_type_{i % 10}")
            assert strategy is not None
        
        strategy_duration = time.perf_counter() - start_time
        
        # 性能断言
        assert strategy_duration < 0.5, f"策略获取耗时过长: {strategy_duration:.3f}s"
        
        # 记录性能指标
        self.performance_metrics["strategy_manager_ops_per_sec"] = operations / strategy_duration

    def test_concurrent_cache_performance(self):
        """测试并发缓存性能"""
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
        
        # 启动并发线程
        threads = []
        overall_start = time.perf_counter()
        
        for thread_id in range(thread_count):
            thread = threading.Thread(target=cache_worker, args=(thread_id,))
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完�?        for thread in threads:
            thread.join()
        
        overall_duration = time.perf_counter() - overall_start
        
        # 收集结果
        thread_durations = []
        while not results_queue.empty():
            thread_durations.append(results_queue.get())
        
        # 性能断言
        assert overall_duration < 5.0, f"并发操作总耗时过长: {overall_duration:.3f}s"
        assert len(thread_durations) == thread_count, "部分线程未完�?
        
        avg_thread_duration = statistics.mean(thread_durations)
        assert avg_thread_duration < 2.0, f"平均线程耗时过长: {avg_thread_duration:.3f}s"
        
        # 记录并发性能指标
        total_operations = thread_count * operations_per_thread * 2  # get + set
        self.performance_metrics["concurrent_ops_per_sec"] = total_operations / overall_duration

    def test_memory_usage_performance(self):
        """测试内存使用性能"""
        import os

        import psutil
        
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB
        
        mock_cache_manager = Mock()
        mock_cache_manager.get.return_value = "x" * 1000  # 1KB数据
        
        adapter = CacheCompatibilityAdapter(mock_cache_manager)
        
        # 执行大量缓存操作
        operations = 10000
        for i in range(operations):
            adapter.get(f"key_{i}", "default")
        
        final_memory = process.memory_info().rss / 1024 / 1024  # MB
        memory_increase = final_memory - initial_memory
        
        # 内存使用断言（不应该有明显的内存泄漏�?        assert memory_increase < 50, f"内存使用增长过多: {memory_increase:.2f}MB"
        
        # 记录内存使用指标
        self.performance_metrics["memory_increase_mb"] = memory_increase

    def test_cache_performance_regression(self):
        """测试缓存性能回归"""
        # 基准性能指标（这些值应该基于历史性能数据设定�?        performance_baselines = {
            "min_adapter_get_ops_per_sec": 50000,
            "min_adapter_set_ops_per_sec": 40000,
            "min_data_manager_cached_ops_per_sec": 1000,
            "min_cache_hit_rate": 0.75,
            "max_memory_increase_mb": 50,
        }
        
        # 运行所有性能测试以收集指�?        self.test_cache_compatibility_adapter_performance()
        self.test_unified_data_manager_cache_performance()
        self.test_cache_hit_rate_performance()
        self.test_memory_usage_performance()
        
        # 检查性能回归
        if "adapter_get_ops_per_sec" in self.performance_metrics:
            assert self.performance_metrics["adapter_get_ops_per_sec"] >= performance_baselines["min_adapter_get_ops_per_sec"], \
                f"Get操作性能回归: {self.performance_metrics['adapter_get_ops_per_sec']:.0f} < {performance_baselines['min_adapter_get_ops_per_sec']}"
        
        if "adapter_set_ops_per_sec" in self.performance_metrics:
            assert self.performance_metrics["adapter_set_ops_per_sec"] >= performance_baselines["min_adapter_set_ops_per_sec"], \
                f"Set操作性能回归: {self.performance_metrics['adapter_set_ops_per_sec']:.0f} < {performance_baselines['min_adapter_set_ops_per_sec']}"
        
        if "data_manager_cached_ops_per_sec" in self.performance_metrics:
            assert self.performance_metrics["data_manager_cached_ops_per_sec"] >= performance_baselines["min_data_manager_cached_ops_per_sec"], \
                f"数据管理器缓存性能回归: {self.performance_metrics['data_manager_cached_ops_per_sec']:.0f} < {performance_baselines['min_data_manager_cached_ops_per_sec']}"
        
        if "adapter_hit_rate" in self.cache_hit_rates:
            assert self.cache_hit_rates["adapter_hit_rate"] >= performance_baselines["min_cache_hit_rate"], \
                f"缓存命中率回�? {self.cache_hit_rates['adapter_hit_rate']:.2%} < {performance_baselines['min_cache_hit_rate']:.2%}"
        
        if "memory_increase_mb" in self.performance_metrics:
            assert self.performance_metrics["memory_increase_mb"] <= performance_baselines["max_memory_increase_mb"], \
                f"内存使用回归: {self.performance_metrics['memory_increase_mb']:.2f}MB > {performance_baselines['max_memory_increase_mb']}MB"

    def teardown_method(self):
        """测试清理"""
        # 输出性能指标用于监控
        if self.performance_metrics:
            print(f"\n性能指标: {self.performance_metrics}")
        if self.cache_hit_rates:
            print(f"缓存命中�? {self.cache_hit_rates}")

if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])

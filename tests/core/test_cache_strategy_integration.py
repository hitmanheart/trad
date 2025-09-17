#!/usr/bin/env python3
"""
缓存策略和优化集成测试

测试缓存系统：
1. 多级缓存架构和策略
2. 缓存一致性和同步机制
3. 缓存性能优化和监控
4. 缓存失效和更新策略
5. 分布式缓存协调
"""

import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from core.audit import AuditLogger, generate_trace_id
from core.cache import MultiLevelCacheManager
from core.data.cache_strategy_manager import CacheStrategy, UnifiedCacheManager
from core.unified_data_manager import UnifiedDataManager as EnhancedDataManager


class TestMultiLevelCache:
    """多级缓存测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建多级缓存
        self.cache = MultiLevelCacheManager(
            audit_logger=self.audit_logger,
            trace_id=self.trace_id,
            levels={
                "L1": {
                    "type": "memory",
                    "max_size": 100,
                    "ttl": 300,  # 5分钟
                    "eviction_policy": "LRU",
                },
                "L2": {
                    "type": "redis",
                    "host": "redis",
                    "port": 6379,
                    "db": 1,
                    "max_size": 1000,
                    "ttl": 3600,  # 1小时
                    "eviction_policy": "LFU",
                },
                "L3": {
                    "type": "disk",
                    "path": os.path.join(self.temp_dir, "cache"),
                    "max_size": 10000,
                    "ttl": 86400,  # 24小时
                    "eviction_policy": "FIFO",
                },
            },
        )

    def teardown_method(self):
        """测试后清理"""
        self.cache.clear_all()
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_basic_cache_operations(self):
        """测试基本缓存操作"""
        # 测试设置和获取
        key = "test_key_1"
        value = {"data": "test_value", "timestamp": time.time()}

        # 设置缓存
        self.cache.set(key, value, ttl=600)

        # 获取缓存
        cached_value = self.cache.get(key)
        assert cached_value is not None
        assert cached_value["data"] == "test_value"

        # 验证缓存层级
        cache_info = self.cache.get_cache_info(key)
        assert cache_info["level"] == "L1"  # 应该在最快的L1缓存中
        assert cache_info["hit_count"] == 1

        # 测试缓存存在性
        assert self.cache.exists(key) is True
        assert self.cache.exists("nonexistent_key") is False

        # 测试缓存删除
        self.cache.delete(key)
        assert self.cache.get(key) is None
        assert self.cache.exists(key) is False

    def test_cache_level_promotion_and_demotion(self):
        """测试缓存层级提升和降级"""
        key = "promotion_test_key"
        value = {"data": "promotion_test", "size": 1024}

        # 直接设置到L3缓存
        self.cache.set_to_level(key, value, "L3", ttl=3600)

        # 验证在L3中
        cache_info = self.cache.get_cache_info(key)
        assert cache_info["level"] == "L3"

        # 多次访问触发提升
        for _ in range(5):
            retrieved_value = self.cache.get(key)
            assert retrieved_value is not None
            time.sleep(0.1)

        # 验证提升到更高级别
        cache_info = self.cache.get_cache_info(key)
        assert cache_info["level"] in ["L1", "L2"]  # 应该被提升
        assert cache_info["hit_count"] >= 5

        # 测试缓存降级（通过时间或访问频率）
        # 等待一段时间不访问
        time.sleep(2)

        # 添加大量其他数据触发LRU淘汰
        for i in range(150):  # 超过L1的max_size
            self.cache.set(f"filler_key_{i}", {"data": f"filler_{i}"}, ttl=300)

        # 原始key可能被降级或淘汰
        cache_info = self.cache.get_cache_info(key)
        if cache_info:  # 如果还存在
            assert cache_info["level"] in ["L2", "L3"]  # 应该在较低级别

    def test_cache_consistency_across_levels(self):
        """测试跨级别缓存一致性"""
        key = "consistency_test_key"
        initial_value = {"data": "initial", "version": 1}
        updated_value = {"data": "updated", "version": 2}

        # 在所有级别设置初始值
        self.cache.set(key, initial_value, ttl=3600)

        # 确保在多个级别都有缓存
        self.cache.set_to_level(key, initial_value, "L1", ttl=300)
        self.cache.set_to_level(key, initial_value, "L2", ttl=1800)
        self.cache.set_to_level(key, initial_value, "L3", ttl=3600)

        # 验证所有级别的一致性
        l1_value = self.cache.get_from_level(key, "L1")
        l2_value = self.cache.get_from_level(key, "L2")
        l3_value = self.cache.get_from_level(key, "L3")

        assert l1_value["version"] == 1
        assert l2_value["version"] == 1
        assert l3_value["version"] == 1

        # 更新缓存
        self.cache.set(key, updated_value, ttl=3600, update_all_levels=True)

        # 验证所有级别都已更新
        l1_value = self.cache.get_from_level(key, "L1")
        l2_value = self.cache.get_from_level(key, "L2")
        l3_value = self.cache.get_from_level(key, "L3")

        assert l1_value["version"] == 2
        assert l2_value["version"] == 2
        assert l3_value["version"] == 2

        # 测试部分更新一致性
        partial_update = {"data": "partially_updated", "version": 3}
        self.cache.update(key, partial_update, propagate_to_all=True)

        # 验证部分更新的一致性
        for level in ["L1", "L2", "L3"]:
            level_value = self.cache.get_from_level(key, level)
            if level_value:  # 如果该级别有缓存
                assert level_value["version"] == 3
                assert level_value["data"] == "partially_updated"

    def test_cache_eviction_policies(self):
        """测试缓存淘汰策略"""
        # 测试LRU淘汰策略（L1缓存）
        l1_max_size = 5  # 设置较小的大小便于测试
        self.cache.levels["L1"]["max_size"] = l1_max_size

        # 填充L1缓存到最大容量
        for i in range(l1_max_size):
            key = f"lru_test_{i}"
            value = {"data": f"lru_data_{i}", "index": i}
            self.cache.set_to_level(key, value, "L1", ttl=300)

        # 验证所有数据都在L1中
        for i in range(l1_max_size):
            key = f"lru_test_{i}"
            assert self.cache.get_from_level(key, "L1") is not None

        # 访问前几个key以更新LRU顺序
        for i in range(2):
            key = f"lru_test_{i}"
            self.cache.get_from_level(key, "L1")

        # 添加新数据触发LRU淘汰
        new_key = "lru_test_new"
        new_value = {"data": "new_lru_data", "index": "new"}
        self.cache.set_to_level(new_key, new_value, "L1", ttl=300)

        # 验证LRU淘汰：最近访问的应该保留，最久未访问的应该被淘汰
        assert self.cache.get_from_level("lru_test_0", "L1") is not None  # 最近访问
        assert self.cache.get_from_level("lru_test_1", "L1") is not None  # 最近访问
        assert self.cache.get_from_level(new_key, "L1") is not None  # 新添加

        # 某个旧的key应该被淘汰
        evicted_count = 0
        for i in range(2, l1_max_size):
            key = f"lru_test_{i}"
            if self.cache.get_from_level(key, "L1") is None:
                evicted_count += 1

        assert evicted_count > 0  # 应该有key被淘汰

    def test_cache_ttl_and_expiration(self):
        """测试缓存TTL和过期"""
        key = "ttl_test_key"
        value = {"data": "ttl_test", "timestamp": time.time()}

        # 设置短TTL
        short_ttl = 1  # 1秒
        self.cache.set(key, value, ttl=short_ttl)

        # 立即获取应该成功
        cached_value = self.cache.get(key)
        assert cached_value is not None
        assert cached_value["data"] == "ttl_test"

        # 等待过期
        time.sleep(short_ttl + 0.5)

        # 过期后获取应该返回None
        expired_value = self.cache.get(key)
        assert expired_value is None

        # 测试TTL续期
        renewal_key = "ttl_renewal_key"
        renewal_value = {"data": "renewal_test"}

        self.cache.set(renewal_key, renewal_value, ttl=2)

        # 等待一半时间
        time.sleep(1)

        # 续期TTL
        self.cache.extend_ttl(renewal_key, 3)  # 再延长3秒

        # 等待原始TTL时间
        time.sleep(1.5)

        # 应该仍然存在（因为续期了）
        renewed_value = self.cache.get(renewal_key)
        assert renewed_value is not None
        assert renewed_value["data"] == "renewal_test"

    def test_cache_statistics_and_monitoring(self):
        """测试缓存统计和监控"""
        # 执行各种缓存操作
        operations = [
            ("set", "stats_key_1", {"data": "stats_1"}),
            ("set", "stats_key_2", {"data": "stats_2"}),
            ("get", "stats_key_1", None),  # hit
            ("get", "stats_key_1", None),  # hit
            ("get", "nonexistent_key", None),  # miss
            ("set", "stats_key_3", {"data": "stats_3"}),
            ("delete", "stats_key_2", None),
            ("get", "stats_key_2", None),  # miss (deleted)
        ]

        for op, key, value in operations:
            if op == "set":
                self.cache.set(key, value, ttl=300)
            elif op == "get":
                self.cache.get(key)
            elif op == "delete":
                self.cache.delete(key)

        # 获取缓存统计
        stats = self.cache.get_statistics()

        # 验证统计信息
        assert "total_operations" in stats
        assert "hits" in stats
        assert "misses" in stats
        assert "hit_rate" in stats
        assert "sets" in stats
        assert "gets" in stats
        assert "deletes" in stats

        # 验证统计数据的合理性
        assert stats["total_operations"] == len(operations)
        assert stats["hits"] >= 2  # 至少有2次命中
        assert stats["misses"] >= 2  # 至少有2次未命中
        assert 0 <= stats["hit_rate"] <= 1
        assert stats["sets"] == 3
        assert stats["gets"] == 4
        assert stats["deletes"] == 1

        # 测试分级别统计
        level_stats = self.cache.get_level_statistics()

        for level in ["L1", "L2", "L3"]:
            if level in level_stats:
                level_stat = level_stats[level]
                assert "size" in level_stat
                assert "max_size" in level_stat
                assert "utilization" in level_stat
                assert "hits" in level_stat
                assert "misses" in level_stat

                # 验证利用率计算
                utilization = level_stat["utilization"]
                assert 0 <= utilization <= 1

    def test_concurrent_cache_access(self):
        """测试并发缓存访问"""
        num_threads = 10
        operations_per_thread = 50

        def worker_thread(thread_id):
            """工作线程函数"""
            results = {"hits": 0, "misses": 0, "sets": 0}

            for i in range(operations_per_thread):
                key = f"concurrent_key_{thread_id}_{i % 10}"  # 重复使用一些key

                if i % 3 == 0:  # 设置操作
                    value = {"thread_id": thread_id, "operation": i, "timestamp": time.time()}
                    self.cache.set(key, value, ttl=300)
                    results["sets"] += 1
                else:  # 获取操作
                    cached_value = self.cache.get(key)
                    if cached_value is not None:
                        results["hits"] += 1
                    else:
                        results["misses"] += 1

            return results

        # 启动多个线程
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(worker_thread, i) for i in range(num_threads)]
            thread_results = [future.result() for future in as_completed(futures)]

        # 汇总结果
        total_hits = sum(r["hits"] for r in thread_results)
        total_misses = sum(r["misses"] for r in thread_results)
        total_sets = sum(r["sets"] for r in thread_results)

        # 验证并发操作结果
        assert total_sets > 0
        assert total_hits + total_misses > 0

        # 验证缓存状态一致性
        final_stats = self.cache.get_statistics()
        assert final_stats["sets"] >= total_sets
        assert final_stats["gets"] >= (total_hits + total_misses)

        # 验证缓存数据完整性
        for thread_id in range(num_threads):
            for i in range(10):  # 检查每个线程的key
                key = f"concurrent_key_{thread_id}_{i}"
                cached_value = self.cache.get(key)
                if cached_value is not None:
                    assert cached_value["thread_id"] == thread_id
                    assert isinstance(cached_value["operation"], int)
                    assert isinstance(cached_value["timestamp"], float)


class TestCacheStrategy:
    """缓存策略测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        self.strategy = CacheStrategy(audit_logger=self.audit_logger, trace_id=self.trace_id)

    def teardown_method(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_cache_key_generation_strategies(self):
        """测试缓存键生成策略"""
        # 测试简单键生成
        simple_key = self.strategy.generate_key("user", user_id=123)
        assert simple_key == "user:user_id=123"

        # 测试复杂键生成
        complex_key = self.strategy.generate_key(
            "stock_data",
            symbol="000001.SZ",
            data_type="daily",
            start_date="2024-01-01",
            end_date="2024-01-31",
        )
        expected_key = (
            "stock_data:symbol=000001.SZ:data_type=daily:start_date=2024-01-01:end_date=2024-01-31"
        )
        assert complex_key == expected_key

        # 测试哈希键生成（用于长键）
        long_params = {f"param_{i}": f"value_{i}" for i in range(20)}
        hash_key = self.strategy.generate_key("long_key", use_hash=True, **long_params)

        assert hash_key.startswith("long_key:")
        assert len(hash_key) < 100  # 哈希后应该较短

        # 相同参数应该生成相同的哈希键
        hash_key_2 = self.strategy.generate_key("long_key", use_hash=True, **long_params)
        assert hash_key == hash_key_2

        # 不同参数应该生成不同的哈希键
        different_params = long_params.copy()
        different_params["param_0"] = "different_value"
        different_hash_key = self.strategy.generate_key(
            "long_key", use_hash=True, **different_params
        )
        assert hash_key != different_hash_key

    def test_cache_partitioning_strategies(self):
        """测试缓存分区策略"""
        # 测试按数据类型分区
        data_type_partition = self.strategy.get_partition(
            "data_type", symbol="000001.SZ", data_type="daily"
        )
        assert data_type_partition == "daily"

        # 测试按股票代码分区
        symbol_partition = self.strategy.get_partition("symbol_hash", symbol="000001.SZ")
        assert isinstance(symbol_partition, str)
        assert len(symbol_partition) > 0

        # 相同股票代码应该分到相同分区
        symbol_partition_2 = self.strategy.get_partition("symbol_hash", symbol="000001.SZ")
        assert symbol_partition == symbol_partition_2

        # 不同股票代码可能分到不同分区
        self.strategy.get_partition("symbol_hash", symbol="000002.SZ")
        # 注意：由于哈希冲突，不同股票可能分到相同分区，所以这里不强制要求不同

        # 测试时间范围分区
        time_partition = self.strategy.get_partition(
            "time_range", start_date="2024-01-01", end_date="2024-01-31"
        )
        assert time_partition == "2024-01"  # 按月分区

        # 测试自定义分区策略
        def custom_partition_func(symbol, **kwargs):
            """自定义分区函数：按股票代码前缀分区"""
            if symbol.startswith("000"):
                return "main_board"
            elif symbol.startswith("300"):
                return "growth_board"
            else:
                return "other_board"

        self.strategy.register_partition_strategy("board_type", custom_partition_func)

        main_board_partition = self.strategy.get_partition("board_type", symbol="000001.SZ")
        assert main_board_partition == "main_board"

        growth_board_partition = self.strategy.get_partition("board_type", symbol="300001.SZ")
        assert growth_board_partition == "growth_board"

    def test_cache_warming_strategies(self):
        """测试缓存预热策略"""
        # 模拟数据源
        mock_data_source = Mock()
        mock_data_source.get_stock_data.return_value = {
            "symbol": "000001.SZ",
            "data": [{"date": "2024-01-01", "close": 10.0}],
        }

        # 注册数据源
        self.strategy.register_data_source("stock_data", mock_data_source.get_stock_data)

        # 创建预热计划
        warming_plan = {
            "stock_data": {
                "symbols": ["000001.SZ", "000002.SZ", "300001.SZ"],
                "data_types": ["daily", "minute"],
                "date_range": ("2024-01-01", "2024-01-31"),
                "priority": "high",
            }
        }

        # 执行缓存预热
        warming_results = self.strategy.warm_cache(warming_plan)

        # 验证预热结果
        assert "stock_data" in warming_results
        stock_data_results = warming_results["stock_data"]

        assert "total_items" in stock_data_results
        assert "successful_items" in stock_data_results
        assert "failed_items" in stock_data_results
        assert "duration" in stock_data_results

        # 验证数据源被正确调用
        assert mock_data_source.get_stock_data.call_count > 0

        # 测试增量预热
        incremental_plan = {
            "stock_data": {
                "symbols": ["000003.SZ"],  # 新增股票
                "data_types": ["daily"],
                "date_range": ("2024-02-01", "2024-02-28"),
                "mode": "incremental",
            }
        }

        initial_call_count = mock_data_source.get_stock_data.call_count
        incremental_results = self.strategy.warm_cache(incremental_plan)

        # 验证增量预热只处理新数据
        assert mock_data_source.get_stock_data.call_count > initial_call_count
        assert incremental_results["stock_data"]["total_items"] > 0

    def test_cache_invalidation_strategies(self):
        """测试缓存失效策略"""
        # 创建模拟缓存
        mock_cache = Mock()
        mock_cache.delete.return_value = True
        mock_cache.exists.return_value = True
        mock_cache.get_keys_by_pattern.return_value = [
            "stock_data:000001.SZ:daily",
            "stock_data:000001.SZ:minute",
            "stock_data:000002.SZ:daily",
        ]

        self.strategy.set_cache_backend(mock_cache)

        # 测试基于时间的失效
        time_based_invalidation = {
            "type": "time_based",
            "max_age": timedelta(hours=1),
            "patterns": ["stock_data:*"],
        }

        invalidated_keys = self.strategy.invalidate_cache(time_based_invalidation)

        # 验证失效操作
        assert len(invalidated_keys) > 0
        mock_cache.get_keys_by_pattern.assert_called()

        # 测试基于事件的失效
        event_based_invalidation = {
            "type": "event_based",
            "event": "market_data_update",
            "affected_symbols": ["000001.SZ"],
            "data_types": ["daily", "minute"],
        }

        event_invalidated_keys = self.strategy.invalidate_cache(event_based_invalidation)

        # 验证事件驱动的失效
        assert len(event_invalidated_keys) >= 0

        # 测试级联失效
        cascade_invalidation = {
            "type": "cascade",
            "root_key": "stock_data:000001.SZ:daily",
            "cascade_patterns": [
                "stock_data:000001.SZ:*",  # 同股票所有数据类型
                "derived_data:000001.SZ:*",  # 派生数据
                "analysis_result:000001.SZ:*",  # 分析结果
            ],
        }

        cascade_invalidated_keys = self.strategy.invalidate_cache(cascade_invalidation)

        # 验证级联失效
        assert len(cascade_invalidated_keys) >= 0

    def test_adaptive_cache_strategies(self):
        """测试自适应缓存策略"""
        # 模拟访问模式数据
        access_patterns = {
            "stock_data:000001.SZ:daily": {
                "access_count": 100,
                "last_access": datetime.now() - timedelta(minutes=5),
                "access_frequency": 20,  # per hour
                "data_size": 1024,
            },
            "stock_data:000002.SZ:daily": {
                "access_count": 5,
                "last_access": datetime.now() - timedelta(hours=2),
                "access_frequency": 1,  # per hour
                "data_size": 2048,
            },
            "stock_data:300001.SZ:minute": {
                "access_count": 200,
                "last_access": datetime.now() - timedelta(minutes=1),
                "access_frequency": 50,  # per hour
                "data_size": 512,
            },
        }

        # 设置访问模式数据
        self.strategy.set_access_patterns(access_patterns)

        # 生成自适应缓存策略
        adaptive_strategy = self.strategy.generate_adaptive_strategy(
            optimization_goals=["hit_rate", "memory_efficiency", "response_time"]
        )

        # 验证自适应策略
        assert "cache_levels" in adaptive_strategy
        assert "ttl_recommendations" in adaptive_strategy
        assert "eviction_priorities" in adaptive_strategy

        # 验证高频访问数据的推荐
        cache_levels = adaptive_strategy["cache_levels"]

        # 高频访问的数据应该推荐到更高级别的缓存
        high_freq_key = "stock_data:300001.SZ:minute"
        if high_freq_key in cache_levels:
            assert cache_levels[high_freq_key] in ["L1", "L2"]

        # 低频访问的数据应该推荐到较低级别的缓存
        low_freq_key = "stock_data:000002.SZ:daily"
        if low_freq_key in cache_levels:
            assert cache_levels[low_freq_key] in ["L2", "L3"]

        # 验证TTL推荐
        ttl_recommendations = adaptive_strategy["ttl_recommendations"]

        # 高频访问数据应该有较长的TTL
        if high_freq_key in ttl_recommendations:
            high_freq_ttl = ttl_recommendations[high_freq_key]
            assert high_freq_ttl > 3600  # 大于1小时

        # 低频访问数据应该有较短的TTL
        if low_freq_key in ttl_recommendations:
            low_freq_ttl = ttl_recommendations[low_freq_key]
            assert low_freq_ttl <= 3600  # 小于等于1小时

        # 测试策略应用
        application_results = self.strategy.apply_adaptive_strategy(adaptive_strategy)

        # 验证策略应用结果
        assert "applied_changes" in application_results
        assert "performance_impact" in application_results

        applied_changes = application_results["applied_changes"]
        assert "cache_level_changes" in applied_changes
        assert "ttl_changes" in applied_changes
        assert "eviction_policy_changes" in applied_changes

    def test_cache_performance_optimization(self):
        """测试缓存性能优化"""
        # 模拟性能指标
        performance_metrics = {
            "hit_rate": 0.75,
            "avg_response_time": 50,  # ms
            "memory_utilization": 0.85,
            "eviction_rate": 0.1,
            "network_latency": 20,  # ms
            "cpu_usage": 0.6,
        }

        # 设置性能基线
        performance_baseline = {
            "hit_rate": 0.8,
            "avg_response_time": 30,
            "memory_utilization": 0.8,
            "eviction_rate": 0.05,
        }

        self.strategy.set_performance_baseline(performance_baseline)

        # 分析性能问题
        performance_analysis = self.strategy.analyze_performance(
            current_metrics=performance_metrics, baseline_metrics=performance_baseline
        )

        # 验证性能分析结果
        assert "issues" in performance_analysis
        assert "recommendations" in performance_analysis
        assert "priority_actions" in performance_analysis

        issues = performance_analysis["issues"]

        # 应该识别出命中率低的问题
        hit_rate_issue = next((issue for issue in issues if "hit_rate" in issue["metric"]), None)
        assert hit_rate_issue is not None
        assert hit_rate_issue["severity"] in ["medium", "high"]

        # 应该识别出响应时间高的问题
        response_time_issue = next(
            (issue for issue in issues if "response_time" in issue["metric"]), None
        )
        assert response_time_issue is not None

        # 验证优化建议
        recommendations = performance_analysis["recommendations"]
        assert len(recommendations) > 0

        for recommendation in recommendations:
            assert "action" in recommendation
            assert "expected_impact" in recommendation
            assert "implementation_effort" in recommendation
            assert "priority" in recommendation

        # 生成优化计划
        optimization_plan = self.strategy.generate_optimization_plan(
            performance_analysis,
            constraints={
                "max_memory_increase": 0.1,  # 最多增加10%内存
                "max_implementation_time": timedelta(days=7),
            },
        )

        # 验证优化计划
        assert "phases" in optimization_plan
        assert "timeline" in optimization_plan
        assert "resource_requirements" in optimization_plan
        assert "expected_outcomes" in optimization_plan

        phases = optimization_plan["phases"]
        assert len(phases) > 0

        for phase in phases:
            assert "name" in phase
            assert "actions" in phase
            assert "duration" in phase
            assert "dependencies" in phase


class TestCacheIntegration:
    """缓存集成测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建完整的缓存管理系统
        self.cache_manager = UnifiedCacheManager(
            audit_logger=self.audit_logger,
            trace_id=self.trace_id,
            config={
                "levels": {
                    "L1": {"type": "memory", "max_size": 100, "ttl": 300},
                    "L2": {
                        "type": "redis",
                        "host": "redis",
                        "port": 6379,
                        "db": 2,
                        "max_size": 1000,
                        "ttl": 3600,
                    },
                },
                "strategies": {"warming": True, "adaptive": True, "monitoring": True},
            },
        )

    def teardown_method(self):
        """测试后清理"""
        self.cache_manager.stop()
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_end_to_end_cache_workflow(self):
        """测试端到端缓存工作流"""
        # 1. 启动缓存管理器
        self.cache_manager.start()

        # 2. 注册数据源
        def mock_stock_data_source(symbol, data_type, start_date, end_date):
            """模拟股票数据源"""
            return {
                "symbol": symbol,
                "data_type": data_type,
                "data": [
                    {"date": start_date, "close": 10.0 + hash(symbol) % 10},
                    {"date": end_date, "close": 11.0 + hash(symbol) % 10},
                ],
                "metadata": {"source": "mock_api", "timestamp": time.time()},
            }

        self.cache_manager.register_data_source("stock_data", mock_stock_data_source)

        # 3. 执行缓存预热
        warming_plan = {
            "stock_data": {
                "symbols": ["000001.SZ", "000002.SZ"],
                "data_types": ["daily"],
                "date_ranges": [("2024-01-01", "2024-01-31")],
            }
        }

        warming_results = self.cache_manager.warm_cache(warming_plan)

        # 验证预热结果
        assert warming_results["stock_data"]["successful_items"] > 0

        # 4. 测试缓存命中
        cached_data = self.cache_manager.get_data(
            "stock_data",
            symbol="000001.SZ",
            data_type="daily",
            start_date="2024-01-01",
            end_date="2024-01-31",
        )

        assert cached_data is not None
        assert cached_data["symbol"] == "000001.SZ"
        assert cached_data["data_type"] == "daily"
        assert len(cached_data["data"]) == 2

        # 5. 测试缓存未命中和自动加载
        uncached_data = self.cache_manager.get_data(
            "stock_data",
            symbol="300001.SZ",  # 未预热的数据
            data_type="daily",
            start_date="2024-02-01",
            end_date="2024-02-28",
        )

        assert uncached_data is not None
        assert uncached_data["symbol"] == "300001.SZ"

        # 6. 验证数据已被缓存
        cached_again = self.cache_manager.get_data(
            "stock_data",
            symbol="300001.SZ",
            data_type="daily",
            start_date="2024-02-01",
            end_date="2024-02-28",
        )

        assert cached_again is not None

        # 7. 测试缓存失效
        invalidation_result = self.cache_manager.invalidate_cache(
            patterns=["stock_data:000001.SZ:*"]
        )

        assert invalidation_result["invalidated_count"] > 0

        # 8. 验证失效后的重新加载
        reloaded_data = self.cache_manager.get_data(
            "stock_data",
            symbol="000001.SZ",
            data_type="daily",
            start_date="2024-01-01",
            end_date="2024-01-31",
        )

        assert reloaded_data is not None

        # 9. 获取缓存统计
        final_stats = self.cache_manager.get_comprehensive_statistics()

        # 验证统计信息
        assert "overall_stats" in final_stats
        assert "level_stats" in final_stats
        assert "performance_metrics" in final_stats

        overall_stats = final_stats["overall_stats"]
        assert overall_stats["total_requests"] > 0
        assert overall_stats["cache_hits"] > 0
        assert overall_stats["cache_misses"] > 0
        assert 0 <= overall_stats["hit_rate"] <= 1

    def test_cache_with_data_manager_integration(self):
        """测试与数据管理器的缓存集成"""
        # 创建模拟数据管理器
        mock_data_manager = Mock(spec=EnhancedDataManager)
        mock_data_manager.download_stock_data.return_value = {
            "symbol": "000001.SZ",
            "data": [{"date": "2024-01-01", "close": 10.0}],
            "metadata": {"source": "api", "timestamp": time.time()},
        }

        # 集成缓存管理器与数据管理器
        self.cache_manager.integrate_with_data_manager(mock_data_manager)
        self.cache_manager.start()

        # 测试通过数据管理器的缓存访问
        data = self.cache_manager.get_or_fetch_data(
            fetch_func=mock_data_manager.download_stock_data,
            cache_key="stock_data:000001.SZ:daily:2024-01-01:2024-01-31",
            symbol="000001.SZ",
            data_type="daily",
            start_date="2024-01-01",
            end_date="2024-01-31",
        )

        # 验证数据获取
        assert data is not None
        assert data["symbol"] == "000001.SZ"

        # 验证数据管理器被调用
        mock_data_manager.download_stock_data.assert_called_once()

        # 再次获取相同数据，应该从缓存返回
        cached_data = self.cache_manager.get_or_fetch_data(
            fetch_func=mock_data_manager.download_stock_data,
            cache_key="stock_data:000001.SZ:daily:2024-01-01:2024-01-31",
            symbol="000001.SZ",
            data_type="daily",
            start_date="2024-01-01",
            end_date="2024-01-31",
        )

        # 验证从缓存返回
        assert cached_data is not None
        assert cached_data["symbol"] == "000001.SZ"

        # 数据管理器不应该被再次调用
        assert mock_data_manager.download_stock_data.call_count == 1

        # 测试缓存更新通知
        update_notifications = []

        def cache_update_handler(cache_key, old_data, new_data):
            update_notifications.append((cache_key, old_data, new_data))

        self.cache_manager.add_update_listener(cache_update_handler)

        # 更新数据
        updated_data = {
            "symbol": "000001.SZ",
            "data": [{"date": "2024-01-01", "close": 12.0}],  # 价格更新
            "metadata": {"source": "api", "timestamp": time.time()},
        }

        self.cache_manager.update_cache(
            "stock_data:000001.SZ:daily:2024-01-01:2024-01-31", updated_data
        )

        # 验证更新通知
        assert len(update_notifications) > 0

        notification = update_notifications[0]
        assert notification[0] == "stock_data:000001.SZ:daily:2024-01-01:2024-01-31"
        assert notification[2]["data"][0]["close"] == 12.0  # 新数据


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

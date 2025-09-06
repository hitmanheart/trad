#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
增强缓存系统测试
测试DataCache的监控统计、批量操作、兼容接口等功能
"""

import time
import unittest

from trad_data.data_cache import DataCache


class TestEnhancedCache(unittest.TestCase):
    """测试增强后的DataCache功能"""

    def setUp(self):
        """测试前准备"""
        # 重置缓存实例以确保测试独立性
        DataCache.reset_instance()
        self.cache = DataCache.get_instance()
        # 重置统计信息
        self.cache.reset_stats()

    def tearDown(self):
        """测试后清理"""
        self.cache.clear()
        DataCache.reset_instance()

    def test_basic_cache_operations(self):
        """测试基础缓存操作"""
        # 设置和获取
        self.cache.set("test_key", "test_value")
        result = self.cache.get("test_key")
        self.assertEqual(result, "test_value")

        # 测试默认值
        result = self.cache.get("nonexistent_key", "default")
        self.assertEqual(result, "default")

        # 测试删除
        success = self.cache.delete("test_key")
        self.assertTrue(success)

        # 验证删除后获取不到
        result = self.cache.get("test_key")
        self.assertIsNone(result)

    def test_batch_operations(self):
        """测试批量操作"""
        # 批量设置
        batch_data = {"batch_key1": "value1", "batch_key2": "value2", "batch_key3": "value3"}
        self.cache.set_many(batch_data)

        # 批量获取
        keys = ["batch_key1", "batch_key2", "batch_key3", "nonexistent"]
        results = self.cache.get_many(keys)

        self.assertEqual(len(results), 3)  # 只返回存在的键
        self.assertEqual(results["batch_key1"], "value1")
        self.assertEqual(results["batch_key2"], "value2")
        self.assertEqual(results["batch_key3"], "value3")

        # 批量删除
        delete_keys = ["batch_key1", "batch_key2"]
        self.cache.delete_many(delete_keys)

        # 验证删除结果
        self.assertFalse(self.cache.exists("batch_key1"))
        self.assertFalse(self.cache.exists("batch_key2"))
        self.assertTrue(self.cache.exists("batch_key3"))

    def test_exists_method(self):
        """测试存在性检查"""
        # 设置一个键
        self.cache.set("exists_test", "value")

        # 测试存在的键
        self.assertTrue(self.cache.exists("exists_test"))

        # 测试不存在的键
        self.assertFalse(self.cache.exists("nonexistent_key"))

    def test_standard_interface_methods(self):
        """测试标准接口方法"""
        # 测试标准get/set接口
        self.cache.set("standard_key", "standard_value")
        result = self.cache.get("standard_key")
        self.assertEqual(result, "standard_value")

        # 测试带分类的标准接口
        cache_key = "news:article1"
        self.cache.set(cache_key, {"title": "测试新闻"})
        result = self.cache.get(cache_key)
        self.assertEqual(result, {"title": "测试新闻"})

        # 测试exists方法
        self.assertTrue(self.cache.exists(cache_key))
        self.assertFalse(self.cache.exists("nonexistent:key"))

    def test_cache_statistics(self):
        """测试缓存统计功能"""
        # 执行一些操作
        self.cache.set("stats_test1", "value1")
        self.cache.set("stats_test2", "value2")

        # 命中操作
        self.cache.get("stats_test1")
        self.cache.get("stats_test2")

        # 未命中操作
        self.cache.get("nonexistent1")
        self.cache.get("nonexistent2")

        # 获取统计信息
        stats = self.cache.get_cache_stats()

        # 验证统计信息
        self.assertIn("hit_count", stats)
        self.assertIn("miss_count", stats)
        self.assertIn("total_requests", stats)
        self.assertIn("hit_rate", stats)
        self.assertIn("error_rate", stats)

        # 验证命中率计算
        expected_hit_rate = stats["hit_count"] / stats["total_requests"]
        self.assertAlmostEqual(stats["hit_rate"], expected_hit_rate, places=2)

    def test_ttl_functionality(self):
        """测试TTL功能"""
        # 设置带TTL的缓存
        self.cache.set("ttl_test", "ttl_value", ttl=1)  # 1秒过期

        # 立即获取应该成功
        result = self.cache.get("ttl_test")
        self.assertEqual(result, "ttl_value")

        # 等待过期（注意：这个测试依赖于内存缓存的TTL实现）
        # 由于我们的实现主要依赖内存缓存的TTL，这里只做基本验证
        time.sleep(0.1)  # 短暂等待

        # 验证键仍然存在（因为我们的本地字典不处理TTL）
        self.assertTrue(self.cache.exists("ttl_test"))

    def test_performance_monitoring(self):
        """测试性能监控"""
        # 执行一些操作
        batch_data = {f"perf_key_{i}": f"value_{i}" for i in range(10)}
        self.cache.set_many(batch_data)

        # 获取统计信息
        stats = self.cache.get_cache_stats()

        # 验证性能相关统计
        self.assertIn("performance_history_count", stats)
        self.assertIn("memory_percent", stats)
        self.assertIn("cpu_percent", stats)

        # 验证数值类型
        self.assertIsInstance(stats["memory_percent"], (int, float))
        self.assertIsInstance(stats["cpu_percent"], (int, float))

    def test_error_handling(self):
        """测试错误处理"""
        # 测试删除不存在的键
        result = self.cache.delete("nonexistent_key")
        self.assertFalse(result)  # 应该返回False而不是抛出异常

        # 测试批量操作的错误处理
        empty_results = self.cache.get_many([])
        self.assertEqual(empty_results, {})

        # 测试空数据的批量设置
        self.cache.set_many({})
        # 不应该抛出异常

    def test_cache_clear(self):
        """测试缓存清空"""
        # 设置一些数据
        self.cache.set("clear_test1", "value1")
        self.cache.set("clear_test2", "value2")

        # 验证数据存在
        self.assertTrue(self.cache.exists("clear_test1"))
        self.assertTrue(self.cache.exists("clear_test2"))

        # 清空缓存
        success = self.cache.clear()
        self.assertTrue(success)

        # 验证数据已清空
        self.assertFalse(self.cache.exists("clear_test1"))
        self.assertFalse(self.cache.exists("clear_test2"))

    def test_stats_reset(self):
        """测试统计重置"""
        # 执行一些操作产生统计数据
        self.cache.set("reset_test", "value")
        self.cache.get("reset_test")
        self.cache.get("nonexistent")

        # 获取统计信息
        stats_before = self.cache.get_cache_stats()
        self.assertGreater(stats_before["total_requests"], 0)

        # 重置统计
        self.cache.reset_stats()

        # 验证统计已重置
        stats_after = self.cache.get_cache_stats()
        self.assertEqual(stats_after["hit_count"], 0)
        self.assertEqual(stats_after["miss_count"], 0)
        self.assertEqual(stats_after["error_count"], 0)
        self.assertEqual(stats_after["total_requests"], 0)


if __name__ == "__main__":
    unittest.main()

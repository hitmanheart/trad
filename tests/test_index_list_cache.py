#!/usr/bin/env python3
"""
指数列表缓存测试

测试IndexListCache的核心功能：
1. 缓存保存和读取
2. 缓存有效性检查
3. 缓存过期处理
4. 健康度指标统计
5. 缓存清理功能
"""

import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, "/app")

from cache.index.index_list_cache import IndexListCache


class TestIndexListCache(unittest.TestCase):
    """指数列表缓存测试类"""

    def setUp(self):
        """测试前准备"""
        # 创建临时目录作为缓存目录
        self.temp_dir = tempfile.mkdtemp()
        self.cache = IndexListCache(cache_dir=self.temp_dir)

        # 测试数据
        self.test_index_list = [
            {
                "symbol": "000001.SH",
                "name": "上证指数",
                "exchange": "上交所",
                "list_date": None,
                "delist_date": None,
                "metadata": {"is_major_index": True, "category": "broad_market"},
            },
            {
                "symbol": "399001.SZ",
                "name": "深证成指",
                "exchange": "深交所",
                "list_date": None,
                "delist_date": None,
                "metadata": {"is_major_index": True, "category": "broad_market"},
            },
            {
                "symbol": "000300.SH",
                "name": "沪深300",
                "exchange": "上交所",
                "list_date": None,
                "delist_date": None,
                "metadata": {"is_major_index": True, "category": "broad_market"},
            },
        ]

    def tearDown(self):
        """测试后清理"""
        # 删除临时目录
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_save_and_get_cached_index_list(self):
        """测试保存和获取缓存的指数列表"""
        # 保存到缓存
        result = self.cache.save_index_list_to_cache(self.test_index_list)
        self.assertTrue(result)

        # 从缓存获取
        cached_data = self.cache.get_cached_index_list()
        self.assertIsNotNone(cached_data)
        self.assertEqual(len(cached_data), 3)

        # 验证数据内容
        self.assertEqual(cached_data[0]["symbol"], "000001.SH")
        self.assertEqual(cached_data[0]["name"], "上证指数")
        self.assertEqual(cached_data[1]["symbol"], "399001.SZ")
        self.assertEqual(cached_data[2]["symbol"], "000300.SH")

    def test_empty_index_list_handling(self):
        """测试空指数列表处理"""
        # 尝试保存空列表
        result = self.cache.save_index_list_to_cache([])
        self.assertFalse(result)

        # 尝试保存None
        result = self.cache.save_index_list_to_cache(None)
        self.assertFalse(result)

    def test_cache_validity_check(self):
        """测试缓存有效性检查"""
        # 初始状态：无缓存
        self.assertFalse(self.cache.is_cache_valid())

        # 保存缓存后：有效
        self.cache.save_index_list_to_cache(self.test_index_list)
        self.assertTrue(self.cache.is_cache_valid())

    def test_cache_expiration(self):
        """测试缓存过期处理"""
        # 保存缓存
        self.cache.save_index_list_to_cache(self.test_index_list)

        # 模拟缓存过期（修改元数据中的创建时间）
        metadata_file = Path(self.temp_dir) / "index_list_metadata.json"
        with open(metadata_file, encoding="utf-8") as f:
            metadata = json.load(f)

        # 将创建时间设置为4天前（超过3天TTL）
        expired_time = datetime.now() - timedelta(days=4)
        metadata["cache_entries"][0]["created_at"] = expired_time.isoformat()

        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)

        # 检查缓存应该无效
        self.assertFalse(self.cache.is_cache_valid())

        # 获取缓存应该返回None
        cached_data = self.cache.get_cached_index_list()
        self.assertIsNone(cached_data)

    def test_cache_stats(self):
        """测试缓存统计信息"""
        # 初始状态统计
        stats = self.cache.get_cache_stats()
        self.assertEqual(stats["cache_entries"], 0)
        self.assertFalse(stats["cache_valid"])

        # 保存缓存后统计
        self.cache.save_index_list_to_cache(self.test_index_list)
        stats = self.cache.get_cache_stats()

        self.assertEqual(stats["cache_entries"], 1)
        self.assertTrue(stats["cache_valid"])
        self.assertGreater(stats["total_size"], 0)

        # 检查健康度指标
        health_metrics = stats["health_metrics"]
        self.assertGreaterEqual(health_metrics["cache_age_hours"], 0)
        self.assertEqual(health_metrics["data_count"], 3)
        self.assertTrue(health_metrics["file_integrity"])
        self.assertGreater(health_metrics["ttl_remaining_hours"], 0)
        self.assertEqual(health_metrics["cache_utilization_ratio"], 1.0)

    def test_clear_cache(self):
        """测试清空缓存"""
        # 保存缓存
        self.cache.save_index_list_to_cache(self.test_index_list)
        self.assertTrue(self.cache.is_cache_valid())

        # 清空缓存
        result = self.cache.clear_cache()
        self.assertTrue(result)

        # 验证缓存已清空
        self.assertFalse(self.cache.is_cache_valid())
        cached_data = self.cache.get_cached_index_list()
        self.assertIsNone(cached_data)

    def test_multiple_cache_entries_cleanup(self):
        """测试多个缓存条目的清理"""
        # 创建多个缓存条目（模拟不同时间的缓存）
        for _i in range(10):
            # 修改缓存TTL以便快速测试
            original_ttl = self.cache.cache_ttl_hours
            self.cache.cache_ttl_hours = 1  # 1小时TTL

            self.cache.save_index_list_to_cache(self.test_index_list)

            # 恢复原始TTL
            self.cache.cache_ttl_hours = original_ttl

        # 检查缓存条目数量应该被限制在max_cache_files以内
        stats = self.cache.get_cache_stats()
        self.assertLessEqual(stats["cache_entries"], self.cache.max_cache_files)

    def test_corrupted_metadata_handling(self):
        """测试损坏的元数据文件处理"""
        # 创建损坏的元数据文件
        metadata_file = Path(self.temp_dir) / "index_list_metadata.json"
        with open(metadata_file, "w", encoding="utf-8") as f:
            f.write("invalid json content")

        # 应该能够处理损坏的元数据
        cached_data = self.cache.get_cached_index_list()
        self.assertIsNone(cached_data)

        # 保存新缓存应该能够恢复
        result = self.cache.save_index_list_to_cache(self.test_index_list)
        self.assertTrue(result)

    def test_missing_data_file_handling(self):
        """测试缺失数据文件的处理"""
        # 保存缓存
        self.cache.save_index_list_to_cache(self.test_index_list)

        # 删除数据文件但保留元数据
        data_files = list(Path(self.temp_dir).glob("index_list_data_*.json"))
        self.assertGreater(len(data_files), 0)

        for data_file in data_files:
            data_file.unlink()

        # 获取缓存应该返回None
        cached_data = self.cache.get_cached_index_list()
        self.assertIsNone(cached_data)


if __name__ == "__main__":
    unittest.main()

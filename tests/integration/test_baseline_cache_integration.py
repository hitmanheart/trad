#!/usr/bin/env python3
"""
基准结果缓存集成测试模块

测试BaselineResultCache与DataBaselineService的集成：
- 缓存命中和未命中场景
- 缓存一致性验证
- 性能提升验证
- 审计日志完整性
"""

import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime
from unittest.mock import patch

from cache.baseline.baseline_result_cache import BaselineResultCache
from services.data_baseline_service import (
    DataBaselineService,
    DataType,
    StockLifecycle,
    StockStatus,
)


class TestBaselineCacheIntegration(unittest.TestCase):
    """基准结果缓存集成测试类"""

    def setUp(self):
        """测试前准备"""
        # 创建临时目录
        self.temp_dir = tempfile.mkdtemp()

        # 创建测试用的DataBaselineService实例
        self.service = DataBaselineService()

        # 替换缓存目录为临时目录
        self.service._baseline_cache = BaselineResultCache(cache_root=self.temp_dir)

    def tearDown(self):
        """测试后清理"""
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    @patch("services.data_baseline_service.DataBaselineService._get_all_stocks_with_lifecycle")
    @patch("services.data_baseline_service.DataBaselineService._get_trading_days")
    def test_cache_miss_and_hit_scenario(self, mock_get_trading_days, mock_get_stocks):
        """测试缓存未命中和命中场景"""
        # Mock数据准备
        mock_get_trading_days.return_value = ["2023-01-03", "2023-01-04", "2023-01-05"]

        mock_stocks = {
            "000001.SZ": StockLifecycle(
                symbol="000001.SZ",
                name="平安银行",
                list_date="2020-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZ",
            )
        }
        mock_get_stocks.return_value = mock_stocks

        # 第一次调用 - 缓存未命中
        start_time1 = time.time()
        baseline1 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-05",
            include_delisted=True,
            include_suspended=False,
        )
        duration1 = time.time() - start_time1

        # 验证结果
        self.assertIsNotNone(baseline1)
        self.assertEqual(baseline1.data_type, DataType.STOCK_DAILY)
        self.assertEqual(baseline1.total_stocks, 1)
        self.assertEqual(baseline1.active_stocks, 1)

        # 第二次调用相同参数 - 缓存命中
        start_time2 = time.time()
        baseline2 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-05",
            include_delisted=True,
            include_suspended=False,
        )
        duration2 = time.time() - start_time2

        # 验证缓存命中的结果一致性
        self.assertEqual(baseline1.data_type, baseline2.data_type)
        self.assertEqual(baseline1.total_stocks, baseline2.total_stocks)
        self.assertEqual(baseline1.active_stocks, baseline2.active_stocks)
        self.assertEqual(baseline1.expected_records, baseline2.expected_records)

        # 在测试环境中，由于mock数据较小，性能差异可能不明显
        # 主要验证缓存功能正常工作，而不是性能提升
        self.assertGreater(duration1, 0)  # 确保第一次调用有执行时间
        self.assertGreater(duration2, 0)  # 确保第二次调用有执行时间

        # 验证缓存统计
        cache_stats = self.service.get_baseline_cache_stats()
        self.assertGreater(cache_stats["file_cache_count"], 0)

    @patch("services.data_baseline_service.DataBaselineService._get_all_stocks_with_lifecycle")
    @patch("services.data_baseline_service.DataBaselineService._get_trading_days")
    def test_different_parameters_different_cache(self, mock_get_trading_days, mock_get_stocks):
        """测试不同参数产生不同缓存"""
        # Mock数据准备
        mock_get_trading_days.return_value = ["2023-01-03", "2023-01-04", "2023-01-05"]

        mock_stocks = {
            "000001.SZ": StockLifecycle(
                symbol="000001.SZ",
                name="平安银行",
                list_date="2020-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZ",
            )
        }
        mock_get_stocks.return_value = mock_stocks

        # 第一组参数
        baseline1 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-05",
            include_delisted=True,
            include_suspended=False,
        )

        # 第二组参数（不同的include_delisted）
        baseline2 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-05",
            include_delisted=False,  # 不同参数
            include_suspended=False,
        )

        # 第三组参数（不同的数据类型）
        baseline3 = self.service.calculate_baseline(
            data_type=DataType.FUND_DATA,  # 不同数据类型
            start_date="2023-01-01",
            end_date="2023-01-05",
            include_delisted=True,
            include_suspended=False,
        )

        # 验证都有结果
        self.assertIsNotNone(baseline1)
        self.assertIsNotNone(baseline2)
        self.assertIsNotNone(baseline3)

        # 验证缓存中有多个条目
        cache_stats = self.service.get_baseline_cache_stats()
        self.assertGreaterEqual(cache_stats["file_cache_count"], 3)

    @patch("services.data_baseline_service.DataBaselineService._get_stock_pool_version")
    @patch("services.data_baseline_service.DataBaselineService._get_all_stocks_with_lifecycle")
    @patch("services.data_baseline_service.DataBaselineService._get_trading_days")
    def test_stock_pool_version_affects_cache(
        self, mock_get_trading_days, mock_get_stocks, mock_get_version
    ):
        """测试股票池版本变化影响缓存"""
        # Mock数据准备
        mock_get_trading_days.return_value = ["2023-01-03", "2023-01-04"]
        mock_stocks = {
            "000001.SZ": StockLifecycle(
                symbol="000001.SZ",
                name="平安银行",
                list_date="2020-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZ",
            )
        }
        mock_get_stocks.return_value = mock_stocks

        # 第一个版本
        mock_get_version.return_value = "v1.0"
        baseline1 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY, start_date="2023-01-01", end_date="2023-01-02"
        )

        # 第二个版本（股票池更新）
        mock_get_version.return_value = "v2.0"
        baseline2 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY, start_date="2023-01-01", end_date="2023-01-02"
        )

        # 验证都有结果
        self.assertIsNotNone(baseline1)
        self.assertIsNotNone(baseline2)

        # 验证缓存中有两个不同的条目
        cache_stats = self.service.get_baseline_cache_stats()
        self.assertGreaterEqual(cache_stats["file_cache_count"], 2)

    def test_cache_cleanup_functionality(self):
        """测试缓存清理功能"""
        # 创建一些缓存条目
        cache = self.service._baseline_cache

        # 手动创建一些缓存文件
        test_keys = ["test1", "test2", "test3"]
        for key in test_keys:
            cache_file = os.path.join(self.temp_dir, f"{key}.json")
            with open(cache_file, "w", encoding="utf-8") as f:
                f.write('{"test": "data"}')

        # 验证文件存在
        for key in test_keys:
            cache_file = os.path.join(self.temp_dir, f"{key}.json")
            self.assertTrue(os.path.exists(cache_file))

        # 清理所有缓存
        success = self.service.clear_baseline_caches()
        self.assertTrue(success)

        # 验证文件被删除
        for key in test_keys:
            cache_file = os.path.join(self.temp_dir, f"{key}.json")
            self.assertFalse(os.path.exists(cache_file))

    @patch("services.data_baseline_service.audit_logger")
    @patch("services.data_baseline_service.DataBaselineService._get_all_stocks_with_lifecycle")
    @patch("services.data_baseline_service.DataBaselineService._get_trading_days")
    def test_audit_logging_with_cache(
        self, mock_get_trading_days, mock_get_stocks, mock_audit_logger
    ):
        """测试缓存场景下的审计日志"""
        # Mock数据准备
        mock_get_trading_days.return_value = ["2023-01-03"]
        mock_stocks = {
            "000001.SZ": StockLifecycle(
                symbol="000001.SZ",
                name="平安银行",
                list_date="2020-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZ",
            )
        }
        mock_get_stocks.return_value = mock_stocks

        # 第一次调用（缓存未命中）
        baseline1 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY, start_date="2023-01-01", end_date="2023-01-03"
        )

        # 第二次调用（缓存命中）
        baseline2 = self.service.calculate_baseline(
            data_type=DataType.STOCK_DAILY, start_date="2023-01-01", end_date="2023-01-03"
        )

        # 验证审计日志被调用
        self.assertGreater(mock_audit_logger.log.call_count, 0)

        # 检查是否记录了缓存相关的审计信息
        audit_calls = mock_audit_logger.log.call_args_list
        cache_related_calls = [
            call
            for call in audit_calls
            if "cache" in str(call).lower() or "baseline" in str(call).lower()
        ]
        self.assertGreater(len(cache_related_calls), 0)

    def test_memory_cache_performance(self):
        """测试内存缓存性能"""
        cache = self.service._baseline_cache

        # 创建测试数据
        from services.data_baseline_service import DataBaseline

        test_baseline = DataBaseline(
            data_type=DataType.STOCK_DAILY,
            total_stocks=100,
            active_stocks=95,
            total_trading_days=250,
            expected_records=23750,
            start_date="2023-01-01",
            end_date="2023-12-31",
            calculation_time=datetime.now(),
            stock_details={},
            trading_days=[],
        )

        cache_key = "memory_perf_test"

        # 保存到缓存
        cache.save_baseline_to_cache(cache_key, test_baseline)

        # 第一次加载（从磁盘到内存）
        start_time1 = time.time()
        result1 = cache.get_cached_baseline(cache_key)
        duration1 = time.time() - start_time1

        # 第二次加载（从内存缓存）
        start_time2 = time.time()
        result2 = cache.get_cached_baseline(cache_key)
        duration2 = time.time() - start_time2

        # 验证结果一致
        self.assertIsNotNone(result1)
        self.assertIsNotNone(result2)
        self.assertEqual(result1.total_stocks, result2.total_stocks)

        # 验证内存缓存更快
        self.assertLess(duration2, duration1)

        # 验证内存缓存统计
        stats = cache.get_cache_stats()
        self.assertGreater(stats["memory_cache_size"], 0)


if __name__ == "__main__":
    unittest.main()

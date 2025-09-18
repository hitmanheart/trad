#!/usr/bin/env python3
"""
缺口分析缓存一致性测试

测试GapAnalysisService的缓存键生成和一致性机制
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import unittest
from datetime import datetime as dt
from unittest.mock import Mock, patch

from services.gap_analysis_service import (
    GapAnalysisService,
    GapInfo,
    GateDecision,
    UnifiedGapAnalysisResult,
)
from trad_data.data_type_definitions import DataType


class TestGapAnalysisCacheConsistency(unittest.TestCase):
    """缺口分析缓存一致性测试类"""

    def setUp(self):
        """测试前置设置"""
        # Mock依赖服务
        self.mock_data_baseline_service = Mock()
        self.mock_stock_pool_manager = Mock()
        self.mock_universe_resolver = Mock()
        self.mock_data_fetcher = Mock()

        # 创建服务实例
        self.service = GapAnalysisService(
            data_baseline_service=self.mock_data_baseline_service,
            stock_pool_manager=self.mock_stock_pool_manager,
            universe_resolver=self.mock_universe_resolver,
            data_fetcher=self.mock_data_fetcher,
        )

        # 清空缓存
        self.service._cache.clear()

    def test_cache_key_with_baseline_hash(self):
        """测试缓存键包含基准摘要哈希"""
        # 准备测试数据
        symbols = ["000001.SZ", "000002.SZ"]
        data_type = DataType.STOCK
        use_full_market = True
        baseline_hash = "abc123def456"

        # 生成缓存键
        cache_key = self.service._generate_cache_key(
            symbols, data_type, use_full_market, baseline_hash
        )

        # 验证缓存键格式
        self.assertIn("gap_analysis", cache_key)
        self.assertIn(data_type.value, cache_key)
        self.assertIn(baseline_hash, cache_key)

        # 验证不同基准哈希生成不同缓存键
        cache_key2 = self.service._generate_cache_key(
            symbols, data_type, use_full_market, "different_hash"
        )
        self.assertNotEqual(cache_key, cache_key2)

    def test_cache_key_without_baseline_hash(self):
        """测试缓存键不包含基准摘要哈希的情况"""
        symbols = ["000001.SZ"]
        data_type = DataType.STOCK
        use_full_market = False

        # 生成缓存键（无基准哈希）
        cache_key = self.service._generate_cache_key(symbols, data_type, use_full_market, None)

        # 验证使用默认值
        self.assertIn("no_baseline", cache_key)

    @patch("services.gap_analysis_service.get_data_baseline_service")
    def test_baseline_summary_hash_generation(self, mock_get_baseline_service):
        """测试基准摘要哈希生成"""
        # 设置mock
        mock_baseline_service = Mock()
        mock_get_baseline_service.return_value = mock_baseline_service

        mock_baseline = Mock()
        mock_baseline_service.get_baseline_summary.return_value = {
            "data_type": "stock",
            "total_stocks": 1000,
            "active_stocks": 950,
            "total_trading_days": 250,
            "expected_records": 237500,
            "start_date": "2023-01-01",
            "end_date": "2023-12-31",
        }

        # 重新初始化服务以使用mock
        self.service.data_baseline_service = mock_baseline_service

        # 创建mock基准对象
        mock_baseline = Mock()

        # 测试正常情况
        hash_result = self.service._generate_baseline_summary_hash(mock_baseline)
        self.assertIsNotNone(hash_result)
        self.assertEqual(len(hash_result), 12)  # MD5哈希截取12位

        # 测试None基准
        hash_result_none = self.service._generate_baseline_summary_hash(None)
        self.assertIsNone(hash_result_none)

    def test_baseline_summary_hash_with_none(self):
        """测试基准摘要为None时的哈希生成"""
        hash_value = self.service._generate_baseline_summary_hash(None)
        self.assertIsNone(hash_value)

    def test_convert_to_baseline_data_type(self):
        """测试数据类型转换方法"""
        # 测试基础数据类型转换
        self.assertEqual(self.service._convert_to_baseline_data_type(DataType.STOCK), "stock")
        self.assertEqual(
            self.service._convert_to_baseline_data_type(DataType.FUND_DATA), "fund_data"
        )
        self.assertEqual(self.service._convert_to_baseline_data_type(DataType.INDEX_DAILY), "index")

    @patch("services.gap_analysis_service.audit_logger")
    @patch("services.gap_analysis_service.get_data_baseline_service")
    def test_cache_hit_with_audit_logging(self, mock_get_baseline_service, mock_audit_logger):
        """测试缓存命中时的审计日志记录"""
        # 模拟基准服务
        mock_baseline_service = Mock()
        mock_baseline_data = {
            "symbols": ["000001", "000002"],
            "total_symbols": 50,
            "date_range": {"start": "2024-01-01", "end": "2024-01-15"},
            "data_completeness": 0.98,
        }
        mock_baseline_service.calculate_baseline.return_value = mock_baseline_data
        mock_get_baseline_service.return_value = mock_baseline_service

        # 模拟_generate_baseline_summary_hash方法返回固定哈希
        with patch.object(
            self.service, "_generate_baseline_summary_hash", return_value="test_hash_123"
        ):
            # 准备缓存数据
            cached_result = UnifiedGapAnalysisResult(
                data_type="stock",
                total_symbols=10,
                total_gaps=2,
                gaps=[
                    GapInfo(
                        symbol="000001",
                        data_type="stock",
                        start_date="2024-01-10",
                        end_date="2024-01-12",
                        gap_days=2,
                    )
                ],
                estimated_time_minutes=1.5,
                estimated_volume_mb=25,
                gate_decision=GateDecision.PASS,
                gate_message="正常处理",
                diagnosis={"status": "normal"},
                trace_id="test-trace-123",
                analysis_timestamp=dt.now().isoformat(),
                cache_hit=True,
            )

            # 手动设置缓存
            cache_key = self.service._generate_cache_key(
                symbols=["000001", "000002"],
                data_type=DataType.STOCK,
                use_full_market=False,
                baseline_summary_hash="test_hash_123",
            )
            # 手动设置缓存 - 使用与服务相同的datetime导入
            from datetime import datetime

            self.service._cache[cache_key] = (cached_result, datetime.now())

            # 执行分析（应该命中缓存）
            result = self.service.analyze_gaps(
                symbols=["000001", "000002"],
                data_type=DataType.STOCK,
                use_full_market=False,
                trace_id="test-trace-123",
            )

            # 验证缓存命中
            self.assertTrue(result.cache_hit)

            # 验证审计日志被调用
            mock_audit_logger.log.assert_called()

            # 检查审计日志参数
            call_args = mock_audit_logger.log.call_args
            self.assertEqual(call_args[1]["stage"], "gap_analysis_cache")
            self.assertEqual(call_args[1]["event"], "cache_hit")
            self.assertIn("cache_key", call_args[1]["data"])
            self.assertIn("baseline_hash", call_args[1]["data"])

    def test_cache_key_compression_for_long_keys(self):
        """测试长缓存键的压缩机制"""
        # 创建一个很长的符号列表
        long_symbols = [f"00000{i:04d}.SZ" for i in range(100)]  # 100个符号
        data_type = DataType.STOCK
        use_full_market = False
        baseline_hash = "a" * 50  # 长基准哈希

        # 生成缓存键
        cache_key = self.service._generate_cache_key(
            long_symbols, data_type, use_full_market, baseline_hash
        )

        # 验证键长度控制
        self.assertLessEqual(len(cache_key), 200)

        # 验证压缩键格式
        if len(cache_key) > 150:  # 如果触发压缩
            self.assertIn("compressed_", cache_key)

    def test_symbols_key_generation_consistency(self):
        """测试符号键生成的一致性"""
        # 测试相同符号不同顺序生成相同键
        symbols1 = ["000001.SZ", "000002.SZ", "000003.SZ"]
        symbols2 = ["000003.SZ", "000001.SZ", "000002.SZ"]  # 不同顺序

        key1 = self.service._generate_cache_key(symbols1, DataType.STOCK, True, "hash123")
        key2 = self.service._generate_cache_key(symbols2, DataType.STOCK, True, "hash123")

        # 验证生成相同缓存键
        self.assertEqual(key1, key2)

        # 测试不同符号生成不同键
        symbols3 = ["000001.SZ", "000002.SZ", "000004.SZ"]  # 不同符号
        key3 = self.service._generate_cache_key(symbols3, DataType.STOCK, True, "hash123")

        self.assertNotEqual(key1, key3)


if __name__ == "__main__":
    unittest.main()

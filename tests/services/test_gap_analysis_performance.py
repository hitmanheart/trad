#!/usr/bin/env python3
"""
缺口分析服务性能测试
测试大数据量、并发访问、缓存性能等场景
"""

import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from unittest.mock import Mock, patch

import pandas as pd

from services.gap_analysis_service import GapAnalysisService, GateDecision
from trad_data.data_type_definitions import DataType


class TestGapAnalysisPerformance(unittest.TestCase):
    """缺口分析服务性能测试类"""

    def setUp(self):
        """测试初始化"""
        self.mock_data_service = Mock()
        self.mock_calendar_service = Mock()
        self.mock_audit_service = Mock()

        # 创建服务实例
        self.gap_service = GapAnalysisService(
            data_service=self.mock_data_service,
            calendar_service=self.mock_calendar_service,
            audit_service=self.mock_audit_service,
        )

    def _create_large_dataset(self, num_symbols=1000, num_days=252):
        """创建大型测试数据集"""
        symbols = [f"{str(i).zfill(6)}.SZ" for i in range(1, num_symbols + 1)]

        # 创建交易日列表（一年的交易日）
        start_date = date(2024, 1, 2)
        trading_days = []
        current_date = start_date

        for __ in range(num_days):
            # 跳过周末（简化处理）
            while current_date.weekday() >= 5:
                current_date += timedelta(days=1)
            trading_days.append(current_date)
            current_date += timedelta(days=1)

        # 创建完整数据集
        data_rows = []
        for symbol in symbols:
            for trade_date in trading_days:
                data_rows.append(
                    {
                        "symbol": symbol,
                        "trade_date": trade_date,
                        "close": 10.0 + (hash(symbol + str(trade_date)) % 100) / 10.0,
                    }
                )

        return symbols, trading_days, pd.DataFrame(data_rows)

    def test_large_dataset_performance(self):
        """测试大数据集处理性能"""
        # 创建大型数据集：1000只股票，252个交易日
        symbols, trading_days, large_dataset = self._create_large_dataset(1000, 252)

        self.mock_calendar_service.get_trading_days.return_value = trading_days
        self.mock_data_service.get_stock_data.return_value = large_dataset

        # 记录开始时间
        start_time = time.time()

        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 记录结束时间
        end_time = time.time()
        execution_time = end_time - start_time

        # 性能断言：处理100万条记录应该在10秒内完成
        self.assertLess(execution_time, 10.0, f"大数据集处理时间过长: {execution_time:.2f}秒")

        # 验证结果正确性
        self.assertIsNotNone(result)
        self.assertEqual(result.gate_decision, GateDecision.PASS)  # 完整数据应该通过

        stock_count = len(symbols)
        day_count = len(trading_days)
        print(
            f"大数据集性能测试: {stock_count}只股票, {day_count}个交易日, "
            f"耗时: {execution_time:.2f}秒"
        )

    def test_concurrent_access_performance(self):
        """测试并发访问性能"""
        # 准备测试数据
        symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
        trading_days = [date(2024, 1, 2), date(2024, 1, 3)]

        mock_data = pd.DataFrame(
            {"symbol": symbols * 2, "trade_date": trading_days * 3, "close": [10.0] * 6}
        )

        self.mock_calendar_service.get_trading_days.return_value = trading_days
        self.mock_data_service.get_stock_data.return_value = mock_data

        def analyze_gaps_worker(worker_id):
            """并发工作线程"""
            start_time = time.time()
            result = self.gap_service.analyze_gaps(
                symbols=symbols, data_type=DataType.STOCK, use_full_market=False
            )
            end_time = time.time()
            return {
                "worker_id": worker_id,
                "execution_time": end_time - start_time,
                "result": result,
            }

        # 启动10个并发线程
        num_threads = 10
        start_time = time.time()

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(analyze_gaps_worker, i) for i in range(num_threads)]
            results = [future.result() for future in as_completed(futures)]

        end_time = time.time()
        total_time = end_time - start_time

        # 验证所有线程都成功完成
        self.assertEqual(len(results), num_threads)

        # 验证结果一致性
        for result_data in results:
            self.assertIsNotNone(result_data["result"])
            self.assertEqual(result_data["result"].gate_decision, GateDecision.PASS)

        # 性能断言：10个并发请求应该在5秒内完成
        self.assertLess(total_time, 5.0, f"并发访问时间过长: {total_time:.2f}秒")

        avg_execution_time = sum(r["execution_time"] for r in results) / len(results)
        print(
            f"并发性能测试: {num_threads}个线程, 总耗时: {total_time:.2f}秒, "
            f"平均单次耗时: {avg_execution_time:.2f}秒"
        )

    @patch("services.gap_analysis_service.GapAnalysisService._get_cached_result")
    @patch("services.gap_analysis_service.GapAnalysisService._cache_result")
    def test_cache_performance(self, mock_cache_set, mock_cache_get):
        """测试缓存性能"""
        symbols = ["000001.SZ", "000002.SZ"]
        trading_days = [date(2024, 1, 2), date(2024, 1, 3)]

        mock_data = pd.DataFrame(
            {"symbol": symbols * 2, "trade_date": trading_days * 2, "close": [10.0] * 4}
        )

        self.mock_calendar_service.get_trading_days.return_value = trading_days
        self.mock_data_service.get_stock_data.return_value = mock_data

        # 第一次调用：缓存未命中
        mock_cache_get.return_value = None

        start_time = time.time()
        result1 = self.gap_service.analyze_gaps(
            symbols=symbols, data_type=DataType.STOCK, use_full_market=False
        )
        first_call_time = time.time() - start_time

        # 验证缓存设置被调用
        mock_cache_set.assert_called_once()

        # 第二次调用：缓存命中
        mock_cache_get.return_value = result1

        start_time = time.time()
        result2 = self.gap_service.analyze_gaps(
            symbols=symbols, data_type=DataType.STOCK, use_full_market=False
        )
        second_call_time = time.time() - start_time

        # 验证缓存命中的性能提升（放宽阈值以适应测试环境差异）
        self.assertLess(second_call_time, first_call_time * 0.5, "缓存命中应该显著提升性能")

        # 验证结果一致性
        self.assertEqual(result1.gate_decision, result2.gate_decision)

        print(
            f"缓存性能测试: 首次调用 {first_call_time:.4f}秒, "
            f"缓存命中 {second_call_time:.4f}秒, "
            f"性能提升: {first_call_time / second_call_time:.1f}倍"
        )

    def test_memory_usage_large_dataset(self):
        """测试大数据集的内存使用"""
        import os

        import psutil

        # 记录初始内存使用
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB

        # 创建超大数据集：5000只股票，500个交易日
        symbols, trading_days, large_dataset = self._create_large_dataset(5000, 500)

        self.mock_calendar_service.get_trading_days.return_value = trading_days
        self.mock_data_service.get_stock_data.return_value = large_dataset

        # 执行分析
        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 记录峰值内存使用
        peak_memory = process.memory_info().rss / 1024 / 1024  # MB
        memory_increase = peak_memory - initial_memory

        # 内存使用断言：处理250万条记录的内存增长应该控制在500MB以内
        self.assertLess(memory_increase, 500, f"内存使用过多: {memory_increase:.1f}MB")

        # 验证结果正确性
        self.assertIsNotNone(result)

        stock_count = len(symbols)
        day_count = len(trading_days)
        print(
            f"内存使用测试: {stock_count}只股票, {day_count}个交易日, "
            f"内存增长: {memory_increase:.1f}MB"
        )

    def test_repeated_calls_performance(self):
        """测试重复调用的性能稳定性"""
        symbols = ["000001.SZ", "000002.SZ"]
        trading_days = [date(2024, 1, 2), date(2024, 1, 3)]

        mock_data = pd.DataFrame(
            {"symbol": symbols * 2, "trade_date": trading_days * 2, "close": [10.0] * 4}
        )

        self.mock_calendar_service.get_trading_days.return_value = trading_days
        self.mock_data_service.get_stock_data.return_value = mock_data

        # 执行100次重复调用
        execution_times = []
        num_calls = 100

        for _i in range(num_calls):
            start_time = time.time()
            result = self.gap_service.analyze_gaps(
                symbols=symbols, data_type=DataType.STOCK, use_full_market=False
            )
            end_time = time.time()
            execution_times.append(end_time - start_time)

            # 验证每次结果的一致性
            self.assertEqual(result.gate_decision, GateDecision.PASS)

        # 计算性能统计
        avg_time = sum(execution_times) / len(execution_times)
        max_time = max(execution_times)
        min_time = min(execution_times)

        # 性能稳定性断言
        self.assertLess(avg_time, 0.1, f"平均执行时间过长: {avg_time:.4f}秒")
        # 放宽性能波动阈值以适应测试环境差异
        self.assertLess(max_time / min_time, 10.0, "性能波动过大")

        print(
            f"重复调用性能测试: {num_calls}次调用, "
            f"平均: {avg_time:.4f}秒, 最大: {max_time:.4f}秒, 最小: {min_time:.4f}秒"
        )


if __name__ == "__main__":
    unittest.main()

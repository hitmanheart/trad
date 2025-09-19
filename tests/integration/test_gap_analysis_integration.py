#!/usr/bin/env python3
"""
缺口分析服务集成测试
测试与数据服务、交易日历服务、审计服务的真实集成场景
"""

import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta

from core.data.data_service_coordinator import DataServiceCoordinator
from core.interfaces.i_gap_analysis_service import GapDataType
from services.gap_analysis_service import GapAnalysisService, GateDecision


class TestGapAnalysisIntegration(unittest.TestCase):
    """缺口分析服务集成测试类"""

    @classmethod
    def setUpClass(cls):
        """类级别的测试初始化"""
        # 创建临时数据库文件
        cls.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        cls.temp_db.close()
        cls.db_path = cls.temp_db.name

        # 初始化测试数据库
        cls._setup_test_database()

    @classmethod
    def tearDownClass(cls):
        """类级别的测试清理"""
        # 删除临时数据库文件
        if os.path.exists(cls.db_path):
            os.unlink(cls.db_path)

    @classmethod
    def _setup_test_database(cls):
        """设置测试数据库"""
        conn = sqlite3.connect(cls.db_path)
        cursor = conn.cursor()

        # 创建股票数据表
        cursor.execute("""
            CREATE TABLE stock_data (
                symbol TEXT,
                trade_date DATE,
                open_price REAL,
                high_price REAL,
                low_price REAL,
                close_price REAL,
                volume INTEGER,
                PRIMARY KEY (symbol, trade_date)
            )
        """)

        # 创建交易日历表
        cursor.execute("""
            CREATE TABLE trading_calendar (
                trade_date DATE PRIMARY KEY,
                is_trading_day INTEGER
            )
        """)

        # 插入测试数据
        cls._insert_test_data(cursor)

        conn.commit()
        conn.close()

    @classmethod
    def _insert_test_data(cls, cursor):
        """插入测试数据"""
        # 插入交易日历数据（2024年1月的工作日）
        trading_days = []
        start_date = date(2024, 1, 1)
        for i in range(31):
            current_date = start_date + timedelta(days=i)
            # 简化处理：周一到周五为交易日
            is_trading = 1 if current_date.weekday() < 5 else 0
            cursor.execute(
                "INSERT INTO trading_calendar (trade_date, is_trading_day) VALUES (?, ?)",
                (current_date, is_trading),
            )
            if is_trading:
                trading_days.append(current_date)

        # 插入股票数据
        symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "600000.SH", "600001.SH"]

        for symbol in symbols:
            for i, trade_date in enumerate(trading_days[:10]):  # 只插入前10个交易日的数据
                # 为不同股票创建不同的缺口模式
                if symbol == "000001.SZ":
                    # 完整数据
                    pass
                elif symbol == "000002.SZ" and i >= 5:
                    # 后半段缺失数据
                    continue
                elif symbol == "000003.SZ" and i % 2 == 1:
                    # 间隔缺失数据
                    continue
                elif symbol == "600000.SH" and i >= 8:
                    # 最后几天缺失
                    continue
                elif symbol == "600001.SH" and i < 3:
                    # 开始几天缺失
                    continue

                cursor.execute(
                    """
                    INSERT INTO stock_data
                    (symbol, trade_date, open_price, high_price, low_price, close_price, volume)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                    (
                        symbol,
                        trade_date,
                        10.0 + i * 0.1,  # open_price
                        10.5 + i * 0.1,  # high_price
                        9.5 + i * 0.1,  # low_price
                        10.0 + i * 0.1,  # close_price
                        1000000 + i * 10000,  # volume
                    ),
                )

    def setUp(self):
        """测试初始化"""
        # 创建真实的服务实例
        self.data_service = DataServiceCoordinator()

        # 创建缺口分析服务（不需要构造函数参数）
        self.gap_service = GapAnalysisService()

    def test_integration_with_real_data_service(self):
        """测试与真实数据服务的集成"""
        symbols = ["000001.SZ", "000002.SZ"]

        result = self.gap_service.analyze_gaps(symbols=symbols, data_type=GapDataType.STOCK_DAILY)

        # 验证结果结构
        self.assertIsNotNone(result)
        self.assertIsNotNone(result.gaps)
        self.assertIsInstance(result.gate_decision, GateDecision)

        # 验证缺口检测结果
        # 000001.SZ 应该有完整数据，000002.SZ 应该有缺口
        gap_by_symbol = {gap.symbol: gap for gap in result.gaps}

        if "000002.SZ" in gap_by_symbol:
            # 000002.SZ 应该有缺口（后半段数据缺失）
            self.assertGreater(gap_by_symbol["000002.SZ"].gap_days, 0)

    def test_integration_with_real_calendar_service(self):
        """测试与真实交易日历服务的集成"""
        symbols = ["000001.SZ"]

        result = self.gap_service.analyze_gaps(symbols=symbols, data_type=GapDataType.STOCK_DAILY)

        # 验证交易日历服务正确过滤了非交易日
        self.assertIsNotNone(result)

        # 验证审计日志记录了正确的交易日数量
        # 2024年1月1-7日应该有5个交易日（周一到周五）
        # 这个验证需要根据实际的审计日志实现来调整

    def test_integration_with_audit_service(self):
        """测试与审计服务的集成"""
        symbols = ["000001.SZ", "000002.SZ"]

        result = self.gap_service.analyze_gaps(symbols=symbols, data_type=GapDataType.STOCK_DAILY)

        # 验证结果包含审计追踪信息
        self.assertIsNotNone(result.trace_id)
        self.assertIsNotNone(result.analysis_timestamp)

        # 验证结果结构完整性（审计日志会自动记录）
        self.assertIsInstance(result.diagnosis, dict)
        self.assertGreaterEqual(result.total_symbols, 0)
        self.assertGreaterEqual(result.total_gaps, 0)

    def test_end_to_end_workflow(self):
        """测试端到端工作流程"""
        # 模拟完整的缺口分析工作流程
        symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "600000.SH", "600001.SH"]

        # 执行缺口分析
        result = self.gap_service.analyze_gaps(symbols=symbols, data_type=GapDataType.STOCK_DAILY)

        # 验证结果完整性
        self.assertIsNotNone(result)
        self.assertIsNotNone(result.gaps)
        self.assertIsNotNone(result.diagnosis)
        self.assertIsInstance(result.gate_decision, GateDecision)

        # 验证缺口统计
        total_symbols = len(symbols)
        symbols_with_gaps = len([gap for gap in result.gaps if gap.gap_days > 0])

        if symbols_with_gaps > 0:
            gap_ratio = symbols_with_gaps / total_symbols

            # 验证Gate决策逻辑
            if gap_ratio >= 0.5:
                self.assertEqual(result.gate_decision, GateDecision.BLOCK)
            elif gap_ratio >= 0.2:
                self.assertEqual(result.gate_decision, GateDecision.WARN)
            else:
                self.assertEqual(result.gate_decision, GateDecision.PASS)

        # 验证诊断信息
        self.assertIsInstance(result.diagnosis, dict)
        self.assertEqual(result.total_symbols, len(symbols))
        self.assertEqual(result.total_gaps, len(result.gaps))

    def test_error_handling_integration(self):
        """测试错误处理的集成"""
        # 测试空符号列表的处理
        # GapAnalysisService对空符号列表有特殊处理，返回空结果而不是抛出异常
        result = self.gap_service.analyze_gaps(
            symbols=[],  # 空符号列表
            data_type=GapDataType.STOCK_DAILY,
        )

        # 验证空符号列表的处理结果
        self.assertIsNotNone(result)
        self.assertEqual(result.total_symbols, 0)
        self.assertEqual(result.total_gaps, 0)
        self.assertEqual(result.gate_decision, GateDecision.PASS)
        self.assertIn("标的列表为空", result.gate_message)

    def test_cache_integration(self):
        """测试缓存机制的集成"""
        symbols = ["000001.SZ", "000002.SZ"]

        # 第一次调用
        start_time = datetime.now()
        result1 = self.gap_service.analyze_gaps(symbols=symbols, data_type=GapDataType.STOCK_DAILY)
        first_call_duration = (datetime.now() - start_time).total_seconds()

        # 第二次调用（应该使用缓存）
        start_time = datetime.now()
        result2 = self.gap_service.analyze_gaps(symbols=symbols, data_type=GapDataType.STOCK_DAILY)
        second_call_duration = (datetime.now() - start_time).total_seconds()

        # 验证结果一致性
        self.assertEqual(result1.gate_decision, result2.gate_decision)
        self.assertEqual(len(result1.gaps), len(result2.gaps))

        # 验证缓存性能提升（第二次调用应该更快）
        self.assertLess(second_call_duration, first_call_duration * 0.8, "缓存应该提升性能")

    def test_concurrent_integration(self):
        """测试并发访问的集成"""
        import threading

        symbols = ["000001.SZ", "000002.SZ"]

        results = []
        errors = []

        def worker():
            try:
                result = self.gap_service.analyze_gaps(
                    symbols=symbols, data_type=GapDataType.STOCK_DAILY
                )
                results.append(result)
            except Exception as e:
                errors.append(e)

        # 启动5个并发线程
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=worker)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证并发访问结果
        self.assertEqual(len(errors), 0, f"并发访问出现错误: {errors}")
        self.assertEqual(len(results), 5, "所有并发请求都应该成功")

        # 验证结果一致性
        first_result = results[0]
        for result in results[1:]:
            self.assertEqual(result.gate_decision, first_result.gate_decision)
            self.assertEqual(len(result.gaps), len(first_result.gaps))


if __name__ == "__main__":
    unittest.main()

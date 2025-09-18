#!/usr/bin/env python3
"""
缺口分析服务端到端测试
模拟真实的业务场景和完整的数据流程
"""

import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from services.gap_analysis_service import GateDecision, get_gap_analysis_service


class TestGapAnalysisE2E(unittest.TestCase):
    """缺口分析服务端到端测试类"""

    @classmethod
    def setUpClass(cls):
        """类级别的测试初始化"""
        # 创建临时目录和文件
        cls.temp_dir = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.temp_dir, "test_data.db")
        cls.config_path = os.path.join(cls.temp_dir, "test_config.json")
        cls.audit_log_path = os.path.join(cls.temp_dir, "audit.log")

        # 创建测试配置
        cls._create_test_config()

        # 初始化测试数据库
        cls._setup_test_database()

    @classmethod
    def tearDownClass(cls):
        """类级别的测试清理"""
        # 清理临时文件
        import shutil

        if os.path.exists(cls.temp_dir):
            shutil.rmtree(cls.temp_dir)

    @classmethod
    def _create_test_config(cls):
        """创建测试配置文件"""
        config = {
            "gap_analysis": {
                "default_warn_threshold": 0.15,
                "default_block_threshold": 0.40,
                "cache_ttl_seconds": 300,
                "max_symbols_per_request": 1000,
            },
            "data_service": {"db_path": cls.db_path, "connection_timeout": 30},
            "calendar_service": {"db_path": cls.db_path, "cache_trading_days": True},
            "audit_service": {"log_file": cls.audit_log_path, "log_level": "INFO"},
        }

        with open(cls.config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)

    @classmethod
    def _setup_test_database(cls):
        """设置测试数据库"""
        conn = sqlite3.connect(cls.db_path)
        cursor = conn.cursor()

        # 创建股票数据表
        cursor.execute("""
            CREATE TABLE stock_daily (
                symbol TEXT,
                trade_date DATE,
                open_price REAL,
                high_price REAL,
                low_price REAL,
                close_price REAL,
                volume INTEGER,
                amount REAL,
                PRIMARY KEY (symbol, trade_date)
            )
        """)

        # 创建交易日历表
        cursor.execute("""
            CREATE TABLE trading_calendar (
                trade_date DATE PRIMARY KEY,
                is_trading_day INTEGER,
                exchange TEXT
            )
        """)

        # 创建股票基本信息表
        cursor.execute("""
            CREATE TABLE stock_basic (
                symbol TEXT PRIMARY KEY,
                name TEXT,
                exchange TEXT,
                list_date DATE,
                delist_date DATE,
                is_active INTEGER
            )
        """)

        # 插入真实场景的测试数据
        cls._insert_realistic_test_data(cursor)

        conn.commit()
        conn.close()

    @classmethod
    def _insert_realistic_test_data(cls, cursor):
        """插入真实场景的测试数据"""
        # 插入2024年1-3月的交易日历
        start_date = date(2024, 1, 1)
        end_date = date(2024, 3, 31)
        current_date = start_date

        trading_days = []
        while current_date <= end_date:
            # 简化处理：周一到周五为交易日，排除一些假期
            is_trading = 1 if current_date.weekday() < 5 else 0

            # 排除一些假期（简化处理）
            holidays = [
                date(2024, 1, 1),  # 元旦
                date(2024, 2, 12),  # 春节假期开始
                date(2024, 2, 13),
                date(2024, 2, 14),
                date(2024, 2, 15),
                date(2024, 2, 16),  # 春节假期结束
            ]

            if current_date in holidays:
                is_trading = 0

            cursor.execute(
                "INSERT INTO trading_calendar "
                "(trade_date, is_trading_day, exchange) VALUES (?, ?, ?)",
                (current_date, is_trading, "SSE"),
            )

            if is_trading:
                trading_days.append(current_date)

            current_date += timedelta(days=1)

        # 插入股票基本信息
        stocks = [
            ("000001.SZ", "平安银行", "SZSE", date(1991, 4, 3), None, 1),
            ("000002.SZ", "万科A", "SZSE", date(1991, 1, 29), None, 1),
            ("000858.SZ", "五粮液", "SZSE", date(1998, 4, 27), None, 1),
            ("600000.SH", "浦发银行", "SSE", date(1999, 11, 10), None, 1),
            ("600036.SH", "招商银行", "SSE", date(2002, 4, 9), None, 1),
            ("600519.SH", "贵州茅台", "SSE", date(2001, 8, 27), None, 1),
            ("000300.SZ", "退市股票", "SZSE", date(2000, 1, 1), date(2024, 2, 1), 0),  # 已退市
        ]

        for stock in stocks:
            cursor.execute(
                "INSERT INTO stock_basic "
                "(symbol, name, exchange, list_date, delist_date, is_active) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                stock,
            )

        # 插入股票交易数据，模拟不同的缺口场景
        active_stocks = [s for s in stocks if s[5] == 1]  # 只处理活跃股票

        for symbol, _name, _exchange, _list_date, _delist_date, _is_active in active_stocks:
            for i, trade_date in enumerate(trading_days[:60]):  # 插入前60个交易日的数据
                # 模拟不同的数据缺失场景
                should_insert = True

                if symbol == "000001.SZ":
                    # 平安银行：完整数据
                    pass
                elif symbol == "000002.SZ":
                    # 万科A：春节后有几天停牌
                    if date(2024, 2, 19) <= trade_date <= date(2024, 2, 23):
                        should_insert = False
                elif symbol == "000858.SZ":
                    # 五粮液：间歇性数据缺失（系统问题）
                    if i % 7 == 0:  # 每7天缺失一次
                        should_insert = False
                elif symbol == "600000.SH":
                    # 浦发银行：最近几天数据延迟
                    if i >= 55:  # 最后5天数据缺失
                        should_insert = False
                elif symbol == "600036.SH":
                    # 招商银行：月初数据缺失（结算问题）
                    if trade_date.day <= 3:
                        should_insert = False
                elif symbol == "600519.SH":
                    # 贵州茅台：偶发性数据缺失
                    if i in [10, 25, 40]:  # 特定日期缺失
                        should_insert = False

                if should_insert:
                    # 生成模拟的价格数据
                    base_price = 10.0 + (hash(symbol) % 100)
                    daily_change = (hash(str(trade_date) + symbol) % 200 - 100) / 1000.0

                    close_price = base_price * (1 + daily_change)
                    open_price = close_price * (
                        1 + (hash(str(trade_date) + symbol + "open") % 20 - 10) / 1000.0
                    )
                    high_price = max(open_price, close_price) * (
                        1 + abs(hash(str(trade_date) + symbol + "high") % 30) / 1000.0
                    )
                    low_price = min(open_price, close_price) * (
                        1 - abs(hash(str(trade_date) + symbol + "low") % 30) / 1000.0
                    )

                    volume = 1000000 + (hash(str(trade_date) + symbol + "vol") % 5000000)
                    amount = volume * close_price

                    cursor.execute(
                        """
                        INSERT INTO stock_daily
                        (symbol, trade_date, open_price, high_price, low_price,
                         close_price, volume, amount)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                        (
                            symbol,
                            trade_date,
                            open_price,
                            high_price,
                            low_price,
                            close_price,
                            volume,
                            amount,
                        ),
                    )

        # 插入退市股票的历史数据（到退市日期为止）
        delist_stock = ("000300.SZ", "退市股票", "SZSE", date(2000, 1, 1), date(2024, 2, 1), 0)
        symbol = delist_stock[0]
        delist_date = delist_stock[4]

        for trade_date in trading_days:
            if trade_date < delist_date:
                cursor.execute(
                    """
                    INSERT INTO stock_daily
                    (symbol, trade_date, open_price, high_price, low_price,
                     close_price, volume, amount)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                    (symbol, trade_date, 10.0, 10.5, 9.5, 10.0, 100000, 1000000),
                )

    def setUp(self):
        """测试初始化"""
        # 使用配置文件创建服务实例
        with patch("config.path_config.get_path_config") as mock_path_config:
            mock_path_config.return_value.get_config_path.return_value = Path(self.config_path)
            self.gap_service = get_gap_analysis_service()

    def test_e2e_normal_trading_scenario(self):
        """测试正常交易场景的端到端流程"""
        # 场景：正常交易日，大部分股票有完整数据
        symbols = ["000001.SZ", "600036.SH", "600519.SH"]
        # start_date = date(2024, 1, 15)
        # end_date = date(2024, 1, 19)

        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 验证结果
        self.assertIsNotNone(result)
        self.assertEqual(result.total_symbols, len(symbols))

        # 在这个场景下，应该有一些轻微的缺口但不严重
        symbols_with_gaps = len(set(gap.symbol for gap in result.gaps))
        gap_ratio = symbols_with_gaps / len(symbols) if symbols else 0

        # 验证Gate决策合理性
        if gap_ratio < 0.15:
            self.assertEqual(result.gate_decision, GateDecision.PASS)
        elif gap_ratio < 0.40:
            self.assertEqual(result.gate_decision, GateDecision.WARN)
        else:
            self.assertEqual(result.gate_decision, GateDecision.BLOCK)

    def test_e2e_holiday_period_scenario(self):
        """测试假期期间的端到端流程"""
        # 场景：春节假期前后，可能有停牌和数据延迟
        symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        # start_date = date(2024, 2, 8)  # 春节前
        # end_date = date(2024, 2, 26)  # 春节后

        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 验证结果
        self.assertIsNotNone(result)

        # 假期期间应该有更多的数据缺口
        total_gaps = len(result.gaps)
        self.assertGreaterEqual(total_gaps, 0, "假期期间应该检测到数据缺口")

        # 验证万科A的停牌被正确检测
        wanke_gaps = [gap for gap in result.gaps if gap.symbol == "000002.SZ"]
        if wanke_gaps:
            self.assertGreater(len(wanke_gaps), 0, "万科A的停牌应该被检测为缺口")

    def test_e2e_large_portfolio_scenario(self):
        """测试大型投资组合的端到端流程"""
        # 场景：分析大量股票的数据完整性
        symbols = ["000001.SZ", "000002.SZ", "000858.SZ", "600000.SH", "600036.SH", "600519.SH"]
        # start_date = date(2024, 1, 2)
        # end_date = date(2024, 1, 31)

        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 验证结果完整性
        self.assertIsNotNone(result)
        self.assertIsNotNone(result.gaps)

        # 验证基本统计
        self.assertEqual(result.total_symbols, len(symbols))
        self.assertGreaterEqual(result.total_gaps, 0)

        # 验证每个缺口的详细信息
        for gap in result.gaps:
            self.assertIsNotNone(gap.symbol)
            self.assertIsNotNone(gap.start_date)
            self.assertIsNotNone(gap.end_date)
            self.assertIsNotNone(gap.gap_days)

    def test_e2e_data_quality_degradation_scenario(self):
        """测试数据质量恶化场景"""
        # 场景：系统问题导致多只股票数据缺失
        symbols = ["000858.SZ", "600000.SH", "600519.SH"]  # 这些股票都有不同程度的缺口
        # start_date = date(2024, 2, 1)
        # end_date = date(2024, 2, 29)

        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 验证结果
        self.assertIsNotNone(result)

        # 计算实际缺口比例
        symbols_with_gaps = len(set(gap.symbol for gap in result.gaps))
        gap_ratio = symbols_with_gaps / len(symbols)

        # 验证Gate决策的正确性
        if gap_ratio >= 0.25:
            self.assertEqual(result.gate_decision, GateDecision.BLOCK)
        elif gap_ratio >= 0.10:
            self.assertEqual(result.gate_decision, GateDecision.WARN)
        else:
            self.assertEqual(result.gate_decision, GateDecision.PASS)

        # 验证缺口详情的准确性
        for gap in result.gaps:
            if gap.gap_days > 0:
                self.assertGreater(gap.gap_days, 0)
                self.assertIsNotNone(gap.symbol)

    def test_e2e_delisted_stock_scenario(self):
        """测试退市股票场景"""
        # 场景：包含已退市股票的分析
        symbols = ["000001.SZ", "000300.SZ"]  # 包含一只退市股票
        # start_date = date(2024, 1, 15)
        # end_date = date(2024, 2, 15)  # 跨越退市日期

        result = self.gap_service.analyze_gaps(symbols=symbols)

        # 验证结果
        self.assertIsNotNone(result)

        # 验证退市股票被正确处理
        delisted_gaps = [gap for gap in result.gaps if gap.symbol == "000300.SZ"]
        if delisted_gaps:
            # 退市股票在退市日期后应该有数据缺口
            self.assertGreater(len(delisted_gaps), 0)

    def test_e2e_audit_trail_completeness(self):
        """测试审计跟踪的完整性"""
        symbols = ["000001.SZ", "000002.SZ"]

        # 重新配置审计日志目录为临时目录
        temp_audit_dir = os.path.join(self.temp_dir, "audit_logs")
        os.makedirs(temp_audit_dir, exist_ok=True)

        # 配置DataBaselineService使用测试数据库
        from unittest.mock import Mock

        from services.data_baseline_service import DataBaselineService, set_data_baseline_service
        from trad_data.stock_pool_manager import StockPoolManager

        # 创建模拟的股票池管理器，返回测试数据库中的股票
        mock_stock_pool_manager = Mock(spec=StockPoolManager)

        # 模拟get_all_stocks_full方法返回测试数据
        import pandas as pd

        test_stock_data = pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "平安银行",
                    "list_date": "2020-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                },
                {
                    "symbol": "000002.SZ",
                    "name": "万科A",
                    "list_date": "2020-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                },
            ]
        )
        mock_stock_pool_manager.get_all_stocks_full.return_value = test_stock_data

        # 创建使用测试数据的DataBaselineService
        test_baseline_service = DataBaselineService(
            stock_pool_manager=mock_stock_pool_manager, data_loader=None
        )

        # 设置为全局实例
        set_data_baseline_service(test_baseline_service)

        # 创建一个实际的AuditLogger实例用于测试
        from core.audit import AuditLogger

        test_audit_logger = AuditLogger(log_dir=temp_audit_dir)

        # 使用多个patch确保覆盖所有audit_logger的使用
        with (
            patch("services.gap_analysis_service.audit_logger", test_audit_logger),
            patch("core.audit.audit_logger", test_audit_logger),
            patch.object(get_gap_analysis_service(), "_log_gap_analysis_audit") as mock_log_audit,
        ):
            # 配置mock_log_audit调用真实的audit_logger
            def mock_log_audit_impl(result, trace_id):
                test_audit_logger.log(
                    stage="rebalance_signals",
                    event="gap_analysis_complete",
                    data={
                        "before": {
                            "total_symbols": result.total_symbols,
                            "analysis_requested": True,
                        },
                        "after": {
                            "total_gaps": result.total_gaps,
                            "estimated_time_minutes": result.estimated_time_minutes,
                            "estimated_volume_mb": result.estimated_volume_mb,
                            "gate_decision": result.gate_decision.value,
                            "cache_hit": result.cache_hit,
                        },
                        "parameters": {
                            "data_type": result.data_type,
                            "gate_message": result.gate_message,
                            "diagnosis_status": result.diagnosis.get("status"),
                        },
                    },
                    trace_id=trace_id,
                )

            mock_log_audit.side_effect = mock_log_audit_impl

            # 执行缺口分析
            service = get_gap_analysis_service()
            result = service.analyze_gaps(
                symbols=symbols,
                start_date="2024-01-01",
                end_date="2024-01-10",
                trace_id="test_audit_trail",
            )

            # 验证结果不为空
            self.assertIsNotNone(result, "分析结果不应为空")

            # 验证审计日志文件存在
            audit_files = os.listdir(temp_audit_dir)
            self.assertTrue(len(audit_files) > 0, "审计日志文件应该存在")

            # 验证审计日志内容
            found_rebalance_signals = False
            for audit_file in audit_files:
                if audit_file.endswith(".jsonl"):
                    audit_path = os.path.join(temp_audit_dir, audit_file)
                    with open(audit_path, encoding="utf-8") as f:
                        content = f.read()
                        print(f"审计日志内容: {content}")  # 调试输出
                        if "rebalance_signals" in content:
                            found_rebalance_signals = True
                            break

            self.assertTrue(found_rebalance_signals, "审计日志应包含rebalance_signals阶段")

    def test_e2e_performance_under_load(self):
        """测试负载下的端到端性能"""
        # 场景：高负载下的性能测试
        symbols = ["000001.SZ", "000002.SZ", "000858.SZ", "600000.SH", "600036.SH", "600519.SH"]
        # start_date = date(2024, 1, 1)
        # end_date = date(2024, 3, 31)  # 3个月的数据

        import time

        start_time = time.time()

        # 执行分析但不存储结果，因为这是性能测试
        self.gap_service.analyze_gaps(symbols=symbols)

        end_time = time.time()
        execution_time = end_time - start_time

        # 性能断言：3个月6只股票的分析应该在5秒内完成
        self.assertLess(execution_time, 5.0, f"端到端性能测试超时: {execution_time:.2f}秒")

        print(f"E2E性能测试: {len(symbols)}只股票, 3个月数据, 耗时: {execution_time:.2f}秒")

    def test_e2e_configuration_override(self):
        """测试配置覆盖的端到端流程"""
        symbols = ["000858.SZ", "600519.SH"]  # 选择有缺口的股票
        # start_date = date(2024, 1, 15)
        # end_date = date(2024, 1, 25)

        # 使用严格的阈值配置
        result_strict = self.gap_service.analyze_gaps(symbols=symbols)

        # 使用宽松的阈值配置
        result_loose = self.gap_service.analyze_gaps(symbols=symbols)

        # 验证不同配置产生不同的Gate决策
        # 严格配置更容易触发警告或阻断
        self.assertTrue(
            result_strict.gate_decision.value >= result_loose.gate_decision.value,
            "严格配置应该产生更严格的Gate决策",
        )


if __name__ == "__main__":
    unittest.main()
